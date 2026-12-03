// G-code interpreter for CPU-C.
//
// Turns a buffer of G-code text into a stream of galvo positions at the XY2-100 frame rate.
// The buffer normally lives in PSRAM; this module only reads it, so it does not care.
//
// The design is a PULL generator: gcode_next_point() produces one position per call, and the
// caller decides when to ask. That keeps parsing decoupled from the frame clock -- a long
// move yields thousands of points from one parsed line, and a run of very short segments
// simply parses more often. The caller can buffer as deeply as it likes without this module
// knowing.
//
// Supported, deliberately a small set:
//   G0            rapid / jump   (laser gated off for the move)
//   G1            linear move    (laser gated per the current M3/M5 state)
//   F             feed in mm/min; overrides mark_speed for the moves that follow
//   G90 / G91     absolute / relative
//   G20 / G21     inches / millimetres
//   M3 / M4       laser on, power from S as a PERCENTAGE (0..100); M4 is a synonym,
//                 not grbl's dynamic-power mode -- there is no feedrate scaling here
//   M5            laser off
//   M600          layer boundary -- see below
//   ; and ( )     comments
//
// Anything else is skipped rather than rejected: a slicer emits plenty of lines that mean
// nothing to a galvo, and stopping on them would be useless.
//
// M600 is the layer boundary. The generator stops at it and reports GCODE_LAYER_END, so the
// caller can park the mirrors, gate the laser off and let CPU-B run the recoat before
// calling gcode_resume() for the next layer. Optional parameters:
//   M600 L<n>     layer index, reported back for progress and resume
//   M600 Z<mm>    layer thickness, passed up for the Z move

#ifndef GCODE_H
#define GCODE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Which M-code ends a layer. Single point of change if the post-processor uses another.
#define GCODE_LAYER_END_MCODE 600

// S word that means full power.
//
// S is a PERCENTAGE, and the chain below it is 1:1 the whole way: s_power becomes the duty
// cycle on Laser_PWM (GP21), the board's LM358 converter turns duty into 0..10 V, and the
// RFL-C200A reads 0..10 V on DB25 pin 12 as 0..100 % power (manual Table 2: "0-10V
// DC=0%-100% power", return on pin 14 AGND). So S70 is 70 % duty is 7 V is 140 W on a
// 200 W head, with no scaling constant anywhere in between.
//
// 100 rather than grbl's usual 1000 so that both lasers on this machine share one scale:
// the fiber reaches this interpreter inside an M611 block, while the 24 V diode channel
// reaches grblHAL on CPU-A, whose $30/$31 are set to 100/1 to match. It also matches the
// JSON API, where laserTest takes power as 10..100.
//
// Two numbers worth knowing against this scale:
//   S10 is the laser's FLOOR, not its minimum useful setting -- Table 3 gives the power
//        range as 20..200 W, so anything below S10 is under-range and undefined.
//   S100 is 200 W. There is no headroom above it; see set_power_from_s() on why an S
//        above full scale is refused rather than clamped.
#define GCODE_S_MAX 100.0f

typedef enum {
    GCODE_POINT = 0,   // a position was produced
    GCODE_LAYER_END,   // hit the layer boundary; caller should recoat, then gcode_resume()
    GCODE_PAUSED,      // gcode_pause() was honoured; gcode_resume() continues
    GCODE_DONE,        // end of buffer
    GCODE_ERROR        // malformed beyond recovery
} gcode_status_t;

typedef struct {
    float x_mm, y_mm;     // where the mirrors should be
    bool  laser_on;       // gate: false on jumps and while M5 is in force
    float power;          // 0..1, from S
} gcode_point_t;

typedef struct {
    // Set these before gcode_load(). Speeds are mm/s and become point spacing at the frame
    // rate; delays are expressed in frames because that is the only clock that exists here.
    float    mark_speed_mm_s;
    float    jump_speed_mm_s;
    uint16_t jump_delay_frames;    // settle after a jump, before the laser may fire
    uint16_t mark_delay_frames;    // settle at the end of a mark, before the next jump
    uint16_t laser_on_delay_frames;// gate the laser this long after motion starts
} gcode_config_t;

extern gcode_config_t gcode_config;

// Point the interpreter at a buffer. Does not copy; the buffer must outlive the run.
void gcode_load(const char *text, size_t len);

// Restart from the beginning of the buffer with modal state reset.
//
// Modal state includes the interpreter's idea of where the mirrors are, which it
// has no way of knowing and therefore zeroes. Call gcode_set_position() straight
// after if the real position is known -- it almost always is.
void gcode_start(void);

// Tell the interpreter where the mirrors actually are.
//
// Nothing moves: this only corrects the interpreter's starting assumption, so the
// first G0 of a program travels from the real position instead of from the field
// origin. It matters because every galvo block is loaded and started separately,
// so without it a 263-layer job sweeps the mirrors in from (0,0) at every single
// layer -- up to 163 mm across the field, 263 times, with the laser gated off but
// the motion very much real. There is no G92 in this dialect to do it from the
// program side.
void gcode_set_position(float x_mm, float y_mm);

// Continue past a GCODE_LAYER_END.
// Stop at the END of the move in progress, not immediately.
//
// A scan cannot be stopped mid-stroke and restarted cleanly: the mirrors would
// hold a stationary position with the beam still part way along a line, and the
// resume would re-light it from standstill, putting a second dose of energy on
// the spot it stopped on. Deferring to the next move boundary costs at most one
// move -- about 45 ms on the longest hatch stroke here, far less on a chord --
// and lands the pause where the beam is already gated off between moves.
//
// Returns through gcode_next_point() as GCODE_PAUSED, which is deliberately NOT
// GCODE_DONE: the caller reports programComplete on DONE, and a pause reported
// as a finished program would have CPU-B tear the job down.
void gcode_pause(void);
void gcode_resume(void);

void gcode_abort(void);
bool gcode_is_running(void);

// Progress reporting.
size_t   gcode_byte_offset(void);
uint32_t gcode_layer_index(void);
float    gcode_layer_thickness_mm(void);

// Produce the next position. Returns GCODE_POINT and fills *out, or one of the other
// statuses, in which case *out is untouched.
gcode_status_t gcode_next_point(gcode_point_t *out);

#endif // GCODE_H
