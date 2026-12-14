// Minimal JSON control API for CPU-C.
//
// Mirrors the envelope CPU-B already speaks to the host, so one client can talk to both
// processors the same way. Commands reach CPU-C either on its own USB CDC port or over the
// UART link from CPU-B, which forwards anything carrying "target":"cpuc".
//
// The parser is deliberately small: it handles a FLAT object of string, bool and number
// values and nothing else. No nesting, no arrays, no escapes. That covers the control
// envelope; bulk scan data is expected to get its own binary framing later.

#ifndef JSON_API_H
#define JSON_API_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>   // uint32_t, for the laser sequencer dwell times

// Big enough for a layer-transfer chunk. The control envelope needs a fraction of this.
#define JSON_API_LINE_CHARS 2048
#define JSON_API_FIRMWARE_VERSION "0.1.0-bringup"

// Which transport a line arrived on; the reply goes back the same way.
typedef enum {
    API_SRC_USB  = 0,   // CPU-C's own USB CDC port
    API_SRC_CPUB = 1,   // UART link from CPU-B
    API_SRC_COUNT
} api_source_t;

typedef void (*api_write_fn)(const char *text);

// Everything the API can read or change. main() owns the hardware and applies these each
// pass, so the API module never touches a GPIO or a state machine itself.
// How long the beam survives the host going quiet. Comfortably longer than the GUI's
// refresh interval, so ordinary scheduling jitter never stutters a burst, and short
// enough that a crashed host, an unplugged cable or a lost release packet is measured in
// tenths of a second of unattended 200 W rather than in however long it takes somebody to
// reach the air switch.
#define LASER_TEST_WATCHDOG_MS 400

// The second limit, and the one the watchdog cannot provide. A host that keeps refreshing
// while nobody is watching -- a wedged key repeat, a stuck mouse button, a GUI looping on
// a held button nobody is holding -- is a perfectly healthy dead-man as far as the
// watchdog is concerned. This caps one burst regardless. Releasing and pressing again
// starts a new one, so it limits unattended emission, not the operator.
#define LASER_TEST_MAX_MS 5000

typedef struct {
    bool debugging_base;        // chatty per-sweep logging on the console
    bool enable_json_response;  // when false only serialPing still answers
    bool galvo_streaming;       // push XY2-100 frames to the PIO

    // Relays. Every one of these is OFF at boot and only closes when asked.
    bool galvo_power;           // K6+K7 together: +/-15 V to the scan head
    bool laser_interlock;       // Interlock_RLY, the RFL-C200A interlock pairs
    bool laser_main_power;      // LaserPowerON  -> REMOTE_PWRON
    bool laser_remote_on;       // LaserRemoteON -> REMOTE_ON

    // Fiber-laser power sequencer.
    //
    // The RFL-C200A has a required order -- interlock closed, then main power, then
    // remote on, with settling in between -- and the reverse on the way down. The three
    // relays above remain individually addressable, because bring-up needs to poke one at
    // a time; this is the sequence for normal use.
    //
    // The API only records the request and the timings. main() steps it, so a sequence
    // lasting seconds never blocks the JSON loop -- the same reason the relays themselves
    // are applied there rather than from a command handler.
    //
    // NOTHING HERE EVER EMITS. Each step forces the beam outputs safe first: the PWM
    // power setpoint to zero and the MOD+ gate low. Powering the laser up is not the same
    // as arming it, and this sequencer deliberately cannot do the second.
    int      laser_seq_request;      // +1 power up, -1 power down, 0 = nothing new
    uint32_t laser_seq_interlock_ms; // dwell after the interlock closes
    uint32_t laser_seq_selftest_ms;  // dwell after remote on, before main power (self-test)
    int      laser_seq_step;         // 0 = idle, else the step in progress (read only)
    bool     laser_seq_up;           // which direction the running sequence is going

    // Red guide beam, RED_Ctrl on DB25 17 (guide 4.7.5). 0.1-1 mW, and the laser enters
    // red-light external control mode by itself 20 s after power-on, so this needs no
    // arming and emits nothing at 1080 nm. It is also the ONLY way to prove the GPIO ->
    // FET -> DB25 chain and its polarity without firing the fiber: 17 and 18 share the
    // same return (pin 20) and the same driver topology, so whichever GPIO level lights
    // the red beam is the level that asserts Laser_EN. Do that first.
    bool     laser_red_light;

    // Emission arm, Laser_EN on DB25 18 (guide 4.7.3 step 5). A LATCH, on purpose,
    // and the only latched thing here that touches emission.
    //
    // Three signals have to agree before any 1080 nm light leaves the head: this
    // arm, the MOD+ gate, and a non-zero setpoint on Laser_PWM. The arm on its own
    // emits nothing -- it makes the laser willing, not firing -- and that is what
    // lets it hold for the hours a build takes without being a 200 W beam left on.
    // The gate is still opened only by the interpreter, one mark at a time, or by
    // laserTest's dead-man.
    //
    // [2026-12-14] It exists because a job could not fire. laserTest asserted
    // Laser_EN for the length of a burst and withdrew it on release, so it was the
    // ONLY thing in this firmware that ever armed the laser. run_gcode_frames drove
    // the gate and the setpoint perfectly and the fiber stayed dark: a hand-held
    // test shot worked, a 131-layer cube produced nothing. A build outlives any
    // dead-man, so a job needs an arm that outlives one too.
    //
    // Arming stays a deliberate human act. The operator sets this before a run and
    // clears it after; no sliced program contains an arming step and none is given
    // one. A file gates a laser somebody has already armed, and cannot arm one.
    bool     laser_armed;

    // Manual emission test (laserTest). THIS ONE EMITS.
    //
    // Dead-man, not a latch. The host does not say "on" and later "off": it says "still
    // on" every few tens of ms, and main() kills the beam the moment one of those is
    // late. A dropped release packet, a hung GUI, a yanked USB cable and a crashed host
    // all look the same from here -- silence -- and silence must mean dark. A plain
    // on/off pair cannot do that: its failure mode is a 200 W beam left on.
    //
    // Two independent limits, because the watchdog only catches a host that STOPS
    // talking. A host that keeps talking while nobody is at the keyboard is caught by the
    // absolute cap instead.
    bool     laser_test_on;          // host asked for emission and is still asking
    float    laser_test_power;       // 0..1 of full scale, clamped on the way in
    uint32_t laser_test_deadline_ms; // refresh by this time or main() drops the beam
    uint32_t laser_test_started_ms;  // when this burst began, for the absolute cap

    // What laser_apply() last wrote to the hardware, for getStatus to report.
    //
    // Set at the choke point rather than at each caller, so it covers the
    // program's S word, laserTest and every gate-off path alike -- there is no
    // way to change the beam without passing through there. Read-back of a
    // commanded value, not a measurement: the RFL-C200A's own power monitor is
    // not wired to this board.
    //
    // The two are reported separately because they are separately true. A
    // rapid inside a scan is (gate shut, setpoint unchanged), so the setpoint
    // alone would claim a beam between marks, and the gate alone would hide
    // what the next mark will fire at.
    float    laser_applied_pct;      // 0..100, the analog setpoint on Laser_PWM
    bool     laser_gate_open;        // Laser_MOD+, the thing that lets light out

    // Bench setpoint (setLaserSetpoint). A measuring instrument, not a beam control.
    //
    // Parks the 0-10 V analog level on Laser_PWM (DB25 12) with the gate SHUT and the
    // arm untouched, and holds it there until something else writes the outputs. It
    // exists so the PWM -> LM358 -> DB25 chain and its trim can be measured against a
    // commanded number, which otherwise needs a running job and reads as a hatch
    // average rather than a level.
    //
    // It cannot emit, and not merely because it is refused in the obvious states:
    // every path that opens the gate writes the power in the SAME laser_apply() call
    // (the interpreter does it per point, laserTest does it per burst), so a parked
    // setpoint is overwritten before any gate it could have influenced is opened. The
    // refusals below are about not having a measurement silently lose a race.
    bool     laser_setpoint_pending; // set by the API, cleared by main() once applied
    float    laser_setpoint_pct;     // 0..100, the level to park on Laser_PWM

    // Manual galvo positioning. setGalvoPosition parks the mirrors at one point instead of
    // running the sweep: main() packs the XY2-100 frames and pushes one of each, and the PIO
    // repeats the last word whenever its FIFO is empty, so the head holds there.
    bool   galvo_position_pending;  // set by the API, cleared by main() once applied
    //: Where the mirrors were last told to be, in mm of field. Written by
    //: setGalvoPosition for a manual park AND by the scan loop for every frame
    //: it pushes, so getStatus reports the live position during a layer rather
    //: than the last park.
    double galvo_position_x_mm;
    double galvo_position_y_mm;
    double galvo_max_x_mm;          // travel limits, filled in by main() at startup so the
    double galvo_max_y_mm;          // API can range check without duplicating the constants

    int  num_points;            // points in the current shape (read only)
    int  shape;                 // 0 = circle, 1 = rectangle (read only)
} api_state_t;

extern api_state_t api_state;

// write_usb / write_cpub send a finished response line on each transport.
void json_api_init(api_write_fn write_usb, api_write_fn write_cpub);

// Feed received bytes. Lines are assembled per source and dispatched on '\n' or '\r'.
void json_api_feed(api_source_t src, char c);

// Unsolicited event, wrapped as {"from":"cpuc",<body>} and sent to whichever transport
// started the current layer. Used for layerComplete and programComplete, which arrive
// without anyone having asked.
void json_api_emit(const char *body);

#endif // JSON_API_H
