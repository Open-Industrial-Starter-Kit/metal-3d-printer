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
