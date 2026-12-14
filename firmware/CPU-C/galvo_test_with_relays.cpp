//[2026-05-21 Hadi]test code Metal 3D Printer Board (RP2350B 80 pins MCU)
//This code send a rectangle on the output to test
// The X,Y,SYNC, and CLK pins are updated according to the new board (GPIO 33–36)
//The PIO0 changed to PIO2
// The line "pio->gpiobase = 0x10;" has been addded to map the address pins of the PIO for RP2350B
//[2026-07-16] Added relay functionality: RELAY1 (GPIO19) and RELAY2 (GPIO20) toggle every 5 seconds
#include <stdio.h>
#include <math.h>
#include "pico/stdlib.h"
#include "hardware/pio.h"
#include "hardware/clocks.h"
#include "hardware/uart.h"
#include "json_api.h"
#include "layer.h"
#include "gcode.h"
#include "hardware/pwm.h"
#include "xy2_100.pio.h"   // NEW: generated from modified PIO file with .side_set 2


// #define PIN_XDATA 2
// #define PIN_YDATA 3
// #define PIN_CLK   4   // first side-set pin
// #define PIN_SYNC  5   // second side-set pin (next GPIO after PIN_CLK)
// #define LED_PIN   25  // onboard LED

//[2026-05-21] The following modification used for RP2350B(80 pins) CPU on physical pins (GPIO 33–36)
#define PIN_XDATA 33 //for CPU-C of Metal 3D Printer Board
#define PIN_YDATA 34 //for CPU-C of Metal 3D Printer Board
#define PIN_CLK   35 //for CPU-C of Metal 3D Printer Board
#define PIN_SYNC  36 //for CPU-C of Metal 3D Printer Board   
#define LED_PIN   2  //onboard LED for CPU-C of Metal 3D Printer Board

//[2026-11-27] Link to CPU-B. UART0 on GP0 (TX) and GP1 (RX), reaching CPU-B's GP5 (RX) and
// GP4 (TX) through the 10R series resistors R90/R91. Mirrors the CPU-B <-> CPU-A link.
#define CPUB_UART        uart0
#define CPUB_UART_TX_PIN 0
#define CPUB_UART_RX_PIN 1
// 2 Mbaud; must match CPUC_BAUD_RATE in the CPU-B firmware.
// NOTE: at this rate the 32 byte hardware RX FIFO fills in ~160 us, so cpub_link_poll()
// has to keep being called from the inner streaming loop (it runs every ~5 us there).
// Anything that blocks longer than 160 us -- a chatty printf to USB CDC with debuggingBase
// on, for instance -- can drop bytes. An IRQ driven ring buffer would remove that risk.
#define CPUB_BAUD_RATE   2000000

//[2026-11-27] Relays driven by CPU-C, named after the nets on the V2 schematic.
//
// Galvo supply. The scan head needs BOTH rails, so the two are driven together as one
// "galvo power" control: energising +15 V without -15 V would feed the head an asymmetric
// supply. They are separate nets on the board, hence two pins.
#define GALVO_NEG_RLY_PIN      19   // PIO_15V_RLY  -> K7, -15 V to the scan head
#define GALVO_POS_RLY_PIN      20   // PIO_PWR_RLY  -> K6, +15 V to the scan head

// K6/K7 are driven ACTIVE-HIGH: a HIGH GPIO turns the TPM40V on, energises the
// coil and feeds the head.
//
// This was briefly inverted on 2026-11-27 after a report that the button showed
// the opposite of reality. That report was a display race in the app -- the
// button re-read a stale cached state right after a click -- and inverting the
// firmware "fixed" the symptom while making the hardware genuinely wrong,
// including powering the head at boot, since the boot loop then drove these
// pins to their new INACTIVE level of HIGH. Confirmed on the bench afterwards:
// with the inversion in place the app read OFF while the head was running.
//
// Kept as named levels rather than a bare 0/1 so the sense is stated once and
// the reported galvoPower keeps meaning "head powered".
#define GALVO_RLY_ACTIVE       1
#define GALVO_RLY_INACTIVE     0

// Raycus RFL-C200A control relays. These are individual relay controls, NOT a power-up
// sequencer: the vendor's required order (RFL-C200A guide 4.6) is interlock closed, then
// REMOTE_ON -- which must be closed BEFORE the laser is powered on -- then, after the 20 s
// self-test, REMOTE_PWRON. Honouring that is the caller's job; setLaserPower does it.
//[2026-12-02] Back to 24/26/25, which was right the first time. The 2026-11-30 change
// to GP13/14/15 was a regression: it was made by reading the schematic PDF's flattened
// text layer, which interleaves tokens from unrelated parts of the sheet and so invented
// a CGP13/14/15 -> relay pairing that does not exist. GP3-GP18 are not connected to
// anything on this board; the pin-block graphics on the CPU-C sheet are the authority
// and they say GP24/25/26.
//
// Confirmed on the bench, not re-read off the page:
//   * With laserMainPower latched true (so the firmware was driving GP15 high), BOTH
//     sides of R99 -- the 0R link in series with Q12's gate -- measured 0 V to GND.
//   * pulsePin on GP26 made a fiber relay tick audibly.
//   * All three relay status LEDs (D89 and friends, a red LED + 10K across each coil)
//     stayed dark throughout, while the galvo pair on GP19/GP20 kept working.
//
// The relays, their TPM40V5NS3 FETs, the 4.7K gate resistors, the 0R links and the 24V_2
// coil rail through P3 were all measured good. Nothing was ever wrong below the GPIO.
//
//   GP24 -> Interlock_RLY     GP26 -> LaserPowerON   (REMOTE_PWRON, K2)
//   GP25 -> LaserRemoteON     GP27 -> LaserErrRST    (not driven here)
//
// Do not "correct" these from the PDF text again. Use pulsePin and listen.
#define LASER_INTERLOCK_RLY_PIN  24   // Interlock_RLY  -> the DB25 interlock pin pairs
#define LASER_MAIN_POWER_RLY_PIN 26   // LaserPowerON   -> REMOTE_PWRON
#define LASER_REMOTE_ON_RLY_PIN  25   // LaserRemoteON  -> REMOTE_ON

// The three Raycus digital control lines this firmware does not use. They are listed here
// only so that boot can hold them at a known level instead of leaving them floating --
// nothing below drives them again.
//
//[2026-12-02] The safe level is LOW, and that is an empirical result, not a reading of the
// schematic. LOW is what these pads were sitting at during the first successful
// RFL-C200A power-up and power-down: unconfigured, so input with the pad's pull-down, which
// is about 0 V into the driver stage. The laser came up with POWER and LASER lit, ALARM
// dark, and nothing emitted. Driving them to that same level only makes the proven state
// deterministic -- a held 0 V instead of a weak pull-down that leakage or a noisy 24 V
// switching edge could lift past the driver's threshold.
//
// The inversion IS resolved, 2026-12-04, and the old note here was wrong. Sheet 6 does not
// take these through the TPM40V5NS3 FETs -- those drive the relays. These five signals
// (PWM_IN, MOD+, Laser_EN, Err_RST, RED_Ctrl) go through U17, a TM74HC245 octal bus
// transceiver: OE tied to GND so the outputs are always on, DIR tied to 5 V so the
// direction is A->B, VCC 5 V. A plain NON-INVERTING buffer. The GPIO level is the DB25
// level, and LOW at boot really is the deasserted, safe state.
//
// Confirmed twice, from opposite directions: the 2026-12-04 emission test only works with
// LASER_EN_ASSERTED 1, and D67 follows setLaserRedLight exactly.
//
// Every buffered output carries its own indicator LED, which makes the board
// self-diagnosing -- pulsePin a line and watch its LED with the laser cold. The fan-out
// runs OPPOSITE to the pin order, so do not count along the row:
//   PWM_IN_Buf=D71  MOD+_Buf=D70  Laser_EN_Buf=D69  Err_RST_Buf=D68  RED_Ctrl_Buf=D67
// D67 is the leftmost of the five. D69 is the known-good reference, since emission proved
// that line end to end.
#define LASER_EN_PIN             23   // Laser_EN       -> DB25 18, emission enable
#define LASER_ERR_RST_PIN        27   // LaserErrRST    -> DB25 21, fault reset

// [2026-12-04] DB25 17 is correct, and the beam now works. SETTLED on hardware.
//
// The board was never at fault: D67 tracked this command on pin 17 the whole time (and
// D68 tracked it on pin 21 during a brief experiment), so both paths were good to the
// connector. Pin 17 is also what the DB25 table and 4.7.5 both say, two sources against
// Appendix 1's lone "pin21" -- and pin 21 is Err_RST, which the beam must not squat on:
// "low level=error reset", so a beam idling LOW would hold the laser in error reset.
//
// The laser was simply ignoring the DB25, because the aiming beam powers up in INTERNAL
// control mode. STA bit 27 is 0=internal / 1=external, and it read 0. Sending "EEABC"
// over the RS-232 service link flipped it to 1 (STA 851984 -> 135069712, the same value
// plus bit 27) and the beam lit from this pin on the next press.
//
// SO: a cold laser may need "EEABC" once before this command does anything. Whether the
// setting survives a power cycle is NOT yet established -- if the beam goes dead again
// after power-up, read STA bit 27 before suspecting the board. See the README's
// "laserSerial" section; the link itself runs on a PIO UART, not uart1.
#define LASER_RED_LIGHT_PIN      28   // LaserRedLight -> DB25 17, red guide beam

#define LASER_CTRL_INACTIVE      0    // deasserted: non-inverting buffer, so LOW

// The level that ASSERTS one of those lines. SETTLED 2026-12-04, no longer a guess.
// At the DB25 the laser wants a high: "connect 5V between pin18 and pin20" to enable
// emission (4.7.3 step 5), "high level=emitting red light" for RED_Ctrl (pin 17 table
// entry). The board between GPIO and DB25 is U17, a non-inverting 74HC245 -- see above --
// so HIGH here is HIGH at the connector. The emission test of 2026-12-04 ran with this at
// 1 and the laser fired, which is the end-to-end proof.
#define LASER_EN_ASSERTED        1

// Beam control, driven per point by the G-code interpreter.
//   Laser_PWM goes to the LM358 PWM-to-0..10 V converter, so it sets POWER.
//   Laser_MOD+ is the RFL-C200A's TTL modulation input, so it is the GATE.
// Both are harmless with only a red pointer attached, and this is the same code path the
// fiber laser will take, so it is worth exercising from the start.
#define LASER_PWM_PIN  21   // Laser_PWM  -> power
#define LASER_MOD_PIN  22   // Laser_MOD+ -> on/off gate
#define LASER_PWM_WRAP 1000 // duty resolution; ~20 kHz so the converter's filter can smooth it

// --- Configurable galvo limits (mm to 16-bit mapping) ---
#define X_MAX_POS_MM   250.0
#define Y_MAX_POS_MM   250.0
#define AXIS_INVERSE_X 0
#define AXIS_INVERSE_Y 0
#define delaygalvo 5 //us
//1730 // delay in ms between sending X and Y frames
//#define NUM_POINTS 16000   // total points for the square
#define PI 3.14159265358979323846
#define SHAPE_CIRCLE     0
#define SHAPE_RECTANGLE  1
#define STEP_SIZE_MM  0.05       // point spacing
#define MAX_POINTS    20000      // max buffer size (safe upper bound)


// Function to linearly interpolate (optional, not needed for circle)
double lerp(double a, double b, double t) { 
    return a + t * (b - a); 
}

// Map float [in_min..in_max] → int [out_min..out_max]
static inline int map_double(double val, double in_min, double in_max, int out_min, int out_max)
{
    return (int)((val - in_min) * (double)(out_max - out_min) / (double)(in_max - in_min) + out_min);
}

// --- Pack XY2-100 frame (C0,C1,C2 + pos in mm) ---
uint32_t pack_xy2_frame(uint8_t c0, uint8_t c1, uint8_t c2,
                        double pos_mm, double axis_max_mm, bool inverse)
{
    // Scale mm → 16-bit range (0..65535)
    int tmp;
    if(inverse)
        tmp = map_double(pos_mm, 0.0, axis_max_mm, 65535, 0);
    else
        tmp = map_double(pos_mm, 0.0, axis_max_mm, 0, 65535);

    // Frame format: [C2 C1 C0 DATA(16) PARITY]
    uint32_t frame = 0;
    c0 &= 1; c1 &= 1; c2 &= 1;

    frame |= (c2 << 19);
    frame |= (c1 << 18);
    frame |= (c0 << 17);
    frame |= ((uint16_t)tmp & 0xFFFF) << 1;

    // Even parity over 19 bits
    uint32_t tmp_frame = frame;
    int ones = 0;
    for (int i = 0; i < 19; i++)
        ones += (tmp_frame >> i) & 1;
    uint8_t parity = ones & 1;
    frame |= parity;

    // Align to top of 32 bits (autopull=20)
    frame <<= (32 - 20);

    return frame;
}

// Convenience wrappers for X and Y
inline uint32_t pack_x_frame(double x_mm, uint8_t c0=1, uint8_t c1=0, uint8_t c2=0) {
    return pack_xy2_frame(c0,c1,c2, x_mm, X_MAX_POS_MM, AXIS_INVERSE_X);
}
inline uint32_t pack_y_frame(double y_mm, uint8_t c0=1, uint8_t c1=0, uint8_t c2=0) {
    return pack_xy2_frame(c0,c1,c2, y_mm, Y_MAX_POS_MM, AXIS_INVERSE_Y);
}


// // --- Pack XY2-100 frame (20 bits) ---
// // input: control bits (C0,C1,C2), 16-bit signed position
// // output: 20-bit word, MSB aligned in 32 bits for PIO (autopull=20)
// uint32_t pack_xy2_frame(uint8_t c0, uint8_t c1, uint8_t c2, int16_t position)
// {
//     // Frame format: [C2 C1 C0 DATA(16) PARITY]
//     uint32_t frame = 0;

//     // mask control bits to 1-bit values
//     c0 &= 1;
//     c1 &= 1;
//     c2 &= 1;

//     // shift control bits into top of frame
//     frame |= (c2 << 19);  
//     frame |= (c1 << 18);
//     frame |= (c0 << 17);

//     // insert 16-bit signed position
//     frame |= ((uint16_t)position & 0xFFFF) << 1;

//     // calculate parity bit (even parity over previous 19 bits)
//     uint32_t tmp = frame;
//     int ones = 0;
//     for (int i = 0; i < 19; i++) {
//         ones += (tmp >> i) & 1;
//     }
//     uint8_t parity = ones & 1;   // if odd, parity=1; if even, parity=0
//     frame |= parity;             // put at bit0

//     // Now align 20 bits into top of 32 bits (for autopull=20)
//     frame <<= (32 - 20);

//     return frame;
// }

// Convenience wrappers for X and Y
// inline uint32_t make_x_frame(int16_t x) { return pack_xy2_frame(0,0,0,x); }
// inline uint32_t make_y_frame(int16_t y) { return pack_xy2_frame(0,0,0,y); }

    // // Arrays to hold precomputed path frames
    // uint32_t x_frames[NUM_POINTS];
    // uint32_t y_frames[NUM_POINTS];
    // // Example: square path coordinates in mm
    // double x_coords[4] = {50, 100, 100,  50};
    // double y_coords[4] = {50,  50, 100, 100};

    // // Linear interpolation helper
    // double lerp(double a, double b, double t) {
    //     return a + (b - a) * t;
    // }



// --- CPU-B link -------------------------------------------------------------------------
// Transport only: bytes are forwarded verbatim in both directions, with no framing or
// parsing, because the CPU-B <-> CPU-C protocol is not decided yet.

static void cpub_link_init(void)
{
    uart_init(CPUB_UART, CPUB_BAUD_RATE);
    gpio_set_function(CPUB_UART_TX_PIN, GPIO_FUNC_UART);
    gpio_set_function(CPUB_UART_RX_PIN, GPIO_FUNC_UART);
    uart_set_hw_flow(CPUB_UART, false, false);
    uart_set_format(CPUB_UART, 8, 1, UART_PARITY_NONE);
    uart_set_fifo_enabled(CPUB_UART, true);
}

static void cpub_link_write(const char *text)
{
    uart_puts(CPUB_UART, text);
}

static void usb_write(const char *text)
{
    fputs(text, stdout);
    fflush(stdout);
}

// Drains both command transports into the JSON API.
// Call this often: the UART FIFO is only 32 bytes deep, and at 115200 baud it fills in
// under 3 ms, so polling once per galvo sweep would drop bytes.
static void api_poll(void)
{
    while (uart_is_readable(CPUB_UART))
        json_api_feed(API_SRC_CPUB, (char)uart_getc(CPUB_UART));

    int c;
    while ((c = getchar_timeout_us(0)) != PICO_ERROR_TIMEOUT)
        json_api_feed(API_SRC_USB, (char)c);
}

static void laser_init(void)
{
    gpio_set_function(LASER_PWM_PIN, GPIO_FUNC_PWM);
    pwm_config cfg = pwm_get_default_config();
    pwm_config_set_clkdiv(&cfg, 7.5f);               // ~20 kHz at wrap 1000
    pwm_config_set_wrap(&cfg, LASER_PWM_WRAP - 1);
    pwm_init(pwm_gpio_to_slice_num(LASER_PWM_PIN), &cfg, true);
    pwm_set_gpio_level(LASER_PWM_PIN, 0);

    gpio_init(LASER_MOD_PIN);
    gpio_set_dir(LASER_MOD_PIN, true);
    gpio_put(LASER_MOD_PIN, 0);                      // gated off
}

static void laser_apply(bool on, float power)
{
    if (power < 0.0f) power = 0.0f;
    if (power > 1.0f) power = 1.0f;
    pwm_set_gpio_level(LASER_PWM_PIN, (uint16_t)(power * (LASER_PWM_WRAP - 1)));
    gpio_put(LASER_MOD_PIN, on);

    // Mirror it into api_state so getStatus can report it. Recorded after the
    // clamp, so what the app shows is what the pins carry and not what a
    // caller asked for. Two stores at the frame rate, same as the position
    // write-back below.
    api_state.laser_applied_pct = power * 100.0f;
    api_state.laser_gate_open   = on;
}

// Feeds the PIO from the interpreter. Paced by the TX FIFO rather than a delay: push while
// there is room and stop when there is not, so the state machines set the rate and the loop
// simply keeps up. This is also the shape DMA will take over later.
static void run_gcode_frames(PIO pio, uint sm_x, uint sm_y)
{
    while (!pio_sm_is_tx_fifo_full(pio, sm_x) && !pio_sm_is_tx_fifo_full(pio, sm_y)) {

        gcode_point_t gp;
        const gcode_status_t st = gcode_next_point(&gp);

        if (st == GCODE_POINT) {
            pio_sm_put(pio, sm_x, pack_x_frame(gp.x_mm));
            pio_sm_put(pio, sm_y, pack_y_frame(gp.y_mm));
            laser_apply(gp.laser_on, gp.power);

            // Keep the reported position live. Without this it only ever held
            // the last setGalvoPosition park, so a status read during a scan
            // showed the mirrors parked while they were drawing. Two stores at
            // the frame rate is nothing next to the FIFO push above, and it
            // means the figure the app shows is the point actually sent.
            api_state.galvo_position_x_mm = gp.x_mm;
            api_state.galvo_position_y_mm = gp.y_mm;
            continue;
        }

        // Anything other than a point ends the run. Gate the beam off before saying so:
        // the recoater sweeps the build area as soon as CPU-B hears this.
        laser_apply(false, 0.0f);

        // The speeds are reported with every completed run on purpose. They live in RAM and
        // survive until CPU-C reboots, so a run started today can still be using speeds some
        // earlier session set -- which makes a timing measured now impossible to reproduce or
        // model unless the run says what it actually used. An F word in the file overrides
        // markSpeed per move, so this is the configured speed, not necessarily the one used.
        char speeds[128];
        snprintf(speeds, sizeof(speeds),
                 ",\"markSpeed\":%.0f,\"jumpSpeed\":%.0f"
                 ",\"jumpDelay\":%u,\"markDelay\":%u,\"laserOnDelay\":%u",
                 (double)gcode_config.mark_speed_mm_s, (double)gcode_config.jump_speed_mm_s,
                 gcode_config.jump_delay_frames, gcode_config.mark_delay_frames,
                 gcode_config.laser_on_delay_frames);

        char body[256];
        if (st == GCODE_LAYER_END) {
            layer_mark_paused();          // partly consumed: awaiting recoat and a resume
            snprintf(body, sizeof(body),
                     "\"event\":\"layerComplete\",\"layer\":%u,\"z\":%.3f%s",
                     (unsigned)gcode_layer_index(), (double)gcode_layer_thickness_mm(),
                     speeds);
        } else if (st == GCODE_PAUSED) {
            // Same buffer state as a layer boundary -- partly consumed, resumable --
            // but a DIFFERENT event, because nothing downstream should recoat. CPU-B
            // treats layerComplete as "the scan is off the bed, sweep now".
            layer_mark_paused();
            snprintf(body, sizeof(body),
                     "\"event\":\"scanPaused\",\"layer\":%u,\"byteOffset\":%u%s",
                     (unsigned)gcode_layer_index(), (unsigned)gcode_byte_offset(), speeds);
        } else if (st == GCODE_ERROR) {
            // A refused program is NOT a finished one. Without this branch GCODE_ERROR fell
            // into the programComplete case below, so a job that stopped on a bad line told
            // CPU-B the layer had scanned perfectly -- and CPU-B would recoat and carry on to
            // the next layer over powder that was never fused. The beam is already gated off
            // by the laser_apply above; this just stops the lie.
            //
            // The byte offset is the useful half of the report: the interpreter refuses an
            // out-of-range S (see set_power_from_s), and the overwhelmingly likely cause is a
            // file written for the old 0..1000 S scale, which this points straight at.
            layer_mark_done();
            // This one DOES disarm, unlike programComplete above. A refused line is a
            // real fault, not a block boundary dressed as one: it happens once, it means
            // the file is wrong, and nothing good follows it. Dark is the right direction
            // to fail in here.
            api_state.laser_armed = false;
            snprintf(body, sizeof(body),
                     "\"event\":\"scanError\",\"layer\":%u,\"byteOffset\":%u%s",
                     (unsigned)gcode_layer_index(), (unsigned)gcode_byte_offset(), speeds);
        } else {
            layer_mark_done();
            // NOTHING IS DISARMED HERE, and that is not an oversight.
            //
            // [2026-12-14] It disarmed here for about an hour, and it broke every build
            // after the first layer. "programComplete" does not mean the program is
            // complete on this machine: CPU-B streams ONE LAYER's galvo block at a time
            // and keeps the M600 for itself, so every layer ends by running out of
            // buffer -- GCODE_DONE, reported as programComplete with layer 0, because
            // the layer counter only advances when the interpreter parses an M600 and it
            // never sees one. Observed over three consecutive layers in the 16:31 log.
            //
            // So there is NO end-of-build signal here to hang anything on. CPU-C cannot
            // tell the last layer from the first; only CPU-B and the operator know. The
            // arm therefore outlives the program, which is also the right answer: it is
            // the operator's latch, and the operator puts it down.
            snprintf(body, sizeof(body), "\"event\":\"programComplete\",\"layer\":%u%s",
                     (unsigned)gcode_layer_index(), speeds);
        }
        json_api_emit(body);
        break;
    }
}

int main() {
    stdio_init_all();

    // sleep_ms(2000);     // wait for terminal to open
    // printf("XY2-100 Protocol with PICO2 PIO...\n");



    //PIO pio = pio0;
    //[2026-05-21] The following modification used for RP2350B(80 pins) CPU
    PIO pio = pio2;// 2026-05-21
    //re-aligned the entire 32-bit internal register bus of PIO2 to look exactly at physical pins 16 through 47.
    pio->gpiobase = 0x10; // FORCES PIO2 to view the High Bank (0x10 = 16)
    uint sm_x = 0;
    uint sm_y = 1;

    // Init LED
    gpio_init(LED_PIN);
    gpio_set_dir(LED_PIN, true);

    //[2026-11-27] Bring up the CPU-B link and the JSON API before the galvo starts
    cpub_link_init();
    laser_init();
    layer_init();
    json_api_init(usb_write, cpub_link_write);
    api_state.galvo_max_x_mm = X_MAX_POS_MM;
    api_state.galvo_max_y_mm = Y_MAX_POS_MM;
    cpub_link_write("{\"from\":\"cpuc\",\"event\":\"linkUp\"}\r\n");

    //[2026-11-27] Every relay starts driven to its INACTIVE level, so nothing is energised
    // by merely powering the board and no coil is left floating. For the galvo pair that
    // level is LOW (see GALVO_RLY_ACTIVE), the same as the laser relays below.
    static const uint laser_relay_pins[] = {
        LASER_INTERLOCK_RLY_PIN, LASER_MAIN_POWER_RLY_PIN, LASER_REMOTE_ON_RLY_PIN,
    };
    for (size_t i = 0; i < sizeof(laser_relay_pins) / sizeof(laser_relay_pins[0]); i++) {
        gpio_init(laser_relay_pins[i]);
        gpio_set_dir(laser_relay_pins[i], true);
        gpio_put(laser_relay_pins[i], 0);
    }
    //[2026-12-02] The Raycus control lines this firmware never asserts used to be left
    // unconfigured, which left them on the pad pull-down rather than held. Drive them to
    // the same level, so the state is held rather than merely probable. Laser_EN is the
    // emission enable, and it boots LOW: whatever a previous session left the machine
    // doing, a board that has just come up is not armed. See LASER_CTRL_INACTIVE for why
    // LOW is safe and why that is not something to re-derive from the schematic.
    //
    // [2026-12-14] It is raised in exactly one place now -- the want_arm block in main()
    // -- and only because setLaserArmed or a test burst asked. The power-up sequencer
    // still cannot arm the laser: powering a laser and arming it stay separate acts.
    static const uint laser_ctrl_pins[] = {
        LASER_EN_PIN, LASER_ERR_RST_PIN, LASER_RED_LIGHT_PIN,
    };
    for (size_t i = 0; i < sizeof(laser_ctrl_pins) / sizeof(laser_ctrl_pins[0]); i++) {
        gpio_init(laser_ctrl_pins[i]);
        gpio_set_dir(laser_ctrl_pins[i], true);
        gpio_put(laser_ctrl_pins[i], LASER_CTRL_INACTIVE);
    }
    static const uint galvo_relay_pins[] = { GALVO_NEG_RLY_PIN, GALVO_POS_RLY_PIN };
    for (size_t i = 0; i < sizeof(galvo_relay_pins) / sizeof(galvo_relay_pins[0]); i++) {
        gpio_init(galvo_relay_pins[i]);
        gpio_set_dir(galvo_relay_pins[i], true);
        gpio_put(galvo_relay_pins[i], GALVO_RLY_INACTIVE);
    }

    // Load programs
    uint offset_master = pio_add_program(pio, &xy2_100_program); // X+CLK+SYNC via side-set
    uint offset_slave  = pio_add_program(pio, &xy2_slave_program);        // Y only

    // SM0: X data + clock 
    pio_sm_config c0 = xy2_100_program_get_default_config(offset_master);
    sm_config_set_out_pins(&c0, PIN_XDATA, 1);     // XDATA pin
    sm_config_set_sideset_pins(&c0, PIN_CLK);      // first side-set pin = CLK,
    //sm_config_set_out_shift(&c0, false, true, 20); // MSB-first, autopull 20 bits

    // SM1: Y data + sync 
    pio_sm_config c1 = xy2_slave_program_get_default_config(offset_slave);
    sm_config_set_out_pins(&c1, PIN_YDATA, 1);
    sm_config_set_sideset_pins(&c1, PIN_SYNC);     // first side-set pin = SYNC
    //sm_config_set_in_pins(&c1, PIN_CLK);
    

    // Shift right (LSB first), no autopull (we manage manually)
    sm_config_set_out_shift(&c0, false, false, 32);//flase:shift left

    // Bit clock: 4 instructions per bit → 2 MHz CLK
    //float div = (float)clock_get_hz(clk_sys) / 8'000'000;
    float div = (float)clock_get_hz(clk_sys) / 32'000'000;
    sm_config_set_clkdiv(&c0, div);
   

    // Init pins for SM0
    pio_gpio_init(pio, PIN_XDATA);
    pio_gpio_init(pio, PIN_CLK);
    //pio_gpio_init(pio, PIN_SYNC);
    pio_sm_set_consecutive_pindirs(pio, sm_x, PIN_XDATA, 1, true); // XDATA
    pio_sm_set_consecutive_pindirs(pio, sm_x, PIN_CLK,   1, true); // CLK
    pio_sm_init(pio, sm_x, offset_master, &c0);

    // Shift right (LSB first), no autopull (we manage manually)
    sm_config_set_out_shift(&c1, false, false, 32);//false: shift left
    //sm_config_set_out_shift(&c1, false, true, 20);
    sm_config_set_clkdiv(&c1, div);

    pio_gpio_init(pio, PIN_YDATA);
    pio_gpio_init(pio, PIN_SYNC);
    pio_sm_set_consecutive_pindirs(pio, sm_y, PIN_YDATA, 1, true);
    pio_sm_set_consecutive_pindirs(pio, sm_y, PIN_SYNC, 1, true); // XDATA
    pio_sm_init(pio, sm_y, offset_slave, &c1);

        // Debug pin GPIO6
    pio_gpio_init(pio, 6);
    pio_sm_set_consecutive_pindirs(pio, sm_y, 6, 1, true);
    sm_config_set_set_pins(&c1, 6, 1);

    const int shift = 32 - 20;
    uint32_t x1_bits = 0b10100000010101010101u << shift;
    uint32_t x2_bits = 0b01010101010101010101u << shift;
    uint32_t y1_bits = 0b10100000010101010101u << shift;
    uint32_t y2_bits = 0b01010101010101010101u << shift;



    // --- NEW: Reset and preload sequence for perfect sync ---
    // Disable both SMs
    pio_sm_set_enabled(pio, sm_x, false);
    pio_sm_set_enabled(pio, sm_y, false);

    // Clear FIFOs
    pio_sm_clear_fifos(pio, sm_x);
    pio_sm_clear_fifos(pio, sm_y);

    // Push initial frames (preload)
    pio_sm_put_blocking(pio, sm_x, 0b11110000111100001111u);
    pio_sm_put_blocking(pio, sm_y, 0b11110000111100001111u);
    //sleep_us(10);
    
    // Restart SMs to wrap_target
    pio_sm_restart(pio, sm_x);
    pio_sm_restart(pio, sm_y);

    // Enable both in exact sync
    pio_enable_sm_mask_in_sync(pio, (1u << sm_x) | (1u << sm_y));
    // --- END NEW ---
    
    uint32_t led_timer = to_ms_since_boot(get_absolute_time());
    uint instr = pio_encode_set(pio_y, 0);

    //[2026-07-16] Relay state and timer
    // last state written to each relay, so the GPIO is only touched on a change
    bool galvo_power_applied      = false;
    bool laser_red_light_applied  = false;
    bool laser_emitting_applied   = false;
    bool laser_en_applied         = false;   // what Laser_EN was last written to
    bool laser_interlock_applied  = false;
    bool laser_main_power_applied = false;
    bool laser_remote_on_applied  = false;




            // // Example: square path coordinates in mm
            // double x_coords[4] = {50, 100, 100,  50};
            // double y_coords[4] = {50,  50, 100, 100};
            // //double y_coords[4] = {100, 100, 100, 100};

            // // Arrays to hold precomputed XY2-100 frames
            // uint32_t x_frames[4];
            // uint32_t y_frames[4];

            // // ---- Precompute all frames once ----
            // for (int i = 0; i < 4; i++) {
            //     x_frames[i] = pack_x_frame(x_coords[i]);
            //     y_frames[i] = pack_y_frame(y_coords[i]);
            // }

    // ---- Parameters ----
    int shape = SHAPE_RECTANGLE;//SHAPE_CIRCLE;   // <-- Select shape here
    //int shape = SHAPE_CIRCLE;
    // Circle parameters
    double center_x = 100.0;  // mm
    double center_y = 100.0;  // mm
    double radius   = 70.0;  // mm
    // Rectangle
    double rect_x1 = 0.0, rect_y1 = 0.0;   // corner 1
    double rect_x2 = 150.0, rect_y2 = 150.0; // opposite corner


        // ---- Buffers ----
    uint32_t x_frames[MAX_POINTS];
    uint32_t y_frames[MAX_POINTS];
    int NUM_POINTS = 0;   // will be computed

    if (shape == SHAPE_CIRCLE) {
        // Perimeter of circle
        double perimeter = 2.0 * M_PI * radius;
        NUM_POINTS = (int)(perimeter / STEP_SIZE_MM + 0.5);
        if (NUM_POINTS > MAX_POINTS) NUM_POINTS = MAX_POINTS;

        for (int i = 0; i < NUM_POINTS; i++) {
            double angle = 2.0 * M_PI * i / NUM_POINTS;
            double x = center_x + radius * cos(angle);
            double y = center_y + radius * sin(angle);

            x_frames[i] = pack_x_frame(x);
            y_frames[i] = pack_y_frame(y);
        }
    }
    else if (shape == SHAPE_RECTANGLE) {
        // Perimeter of rectangle
        double width  = fabs(rect_x2 - rect_x1);
        double height = fabs(rect_y2 - rect_y1);
        double perimeter = 2.0 * (width + height);

        NUM_POINTS = (int)(perimeter / STEP_SIZE_MM + 0.5);
        if (NUM_POINTS > MAX_POINTS) NUM_POINTS = MAX_POINTS;

        double x_coords[4] = {rect_x1, rect_x2, rect_x2, rect_x1};
        double y_coords[4] = {rect_y1, rect_y1, rect_y2, rect_y2};

        int idx = 0;
        int pts_per_edge = NUM_POINTS / 4;

        for (int edge = 0; edge < 4; edge++) {
            int next = (edge + 1) % 4;
            for (int j = 0; j < pts_per_edge && idx < NUM_POINTS; j++) {
                double t = (double)j / (pts_per_edge - 1); 
                double x = x_coords[edge] + (x_coords[next] - x_coords[edge]) * t;
                double y = y_coords[edge] + (y_coords[next] - y_coords[edge]) * t;

                x_frames[idx] = pack_x_frame(x);
                y_frames[idx] = pack_y_frame(y);
                idx++;
            }
        }
        NUM_POINTS = idx; // final count
    }

        // if (shape == SHAPE_CIRCLE) {
        //     // ---- Circle ----
        //     for (int i = 0; i < NUM_POINTS; i++) {
        //         double angle = 2.0 * PI * i / NUM_POINTS;  // 0..2PI
        //         double x = center_x + radius * cos(angle);
        //         double y = center_y + radius * sin(angle);

        //         x_frames[i] = pack_x_frame(x);
        //         y_frames[i] = pack_y_frame(y);
        //     }
        // } else if (shape == SHAPE_RECTANGLE) {
        //     // ---- Rectangle ----
        //     double x_coords[4] = {rect_x1, rect_x2, rect_x2, rect_x1};
        //     double y_coords[4] = {rect_y1, rect_y1, rect_y2, rect_y2};

        //     int idx = 0;
        //     int pts_per_edge = NUM_POINTS / 4;
        //     for (int edge = 0; edge < 4; edge++) {
        //         int next = (edge + 1) % 4;
        //         for (int j = 0; j < pts_per_edge; j++) {
        //             double t = (double)j / (pts_per_edge - 1); // 0..1
        //             double x = x_coords[edge] + (x_coords[next] - x_coords[edge]) * t;
        //             double y = y_coords[edge] + (y_coords[next] - y_coords[edge]) * t;

        //             x_frames[idx] = pack_x_frame(x);
        //             y_frames[idx] = pack_y_frame(y);
        //             idx++;
        //         }
        //     }
        // }

    // Push initial word (sets X)
    // uint32_t Xword = 0b1010101010101010;
    // pio_sm_put_blocking(pio, sm_x, Xword);

    // uint32_t Yword = 0b1010101010101010;
    // pio_sm_put_blocking(pio, sm_y, Yword);
//=================loop=================
    // while (1) {

    //     //sleep_ms(1);
    //     //sleep_us(2000);
    //     //Xword = 0b01010101111101010101u;;  // flip pattern
    //     //pio_sm_put_blocking(pio, sm_x, x_frames[0]); // seamlessly updates
    //     pio_sm_put(pio, sm_x, x_frames[0]);
    //     //Yword = 0b01010101111101010101u;;  // flip pattern
    //     pio_sm_put(pio, sm_y, y_frames[0]); // seamlessly updates
        
    //     //sleep_ms(2);
    //     sleep_us(delaygalvo);
    //     //Xword = 0b10101010101010101010u;;  // flip pattern
    //     pio_sm_put(pio, sm_x, x_frames[1]); // seamlessly updates
    //     //Yword = 0b10101010101010101010u;;  // flip pattern
    //     pio_sm_put(pio, sm_y, y_frames[1]); // seamlessly updates

    //     //sleep_ms(2);
    //     sleep_us(delaygalvo);
    //     pio_sm_put(pio, sm_x, x_frames[2]); // seamlessly updates
    //     pio_sm_put(pio, sm_y, y_frames[2]); // seamlessly updates

    //     //sleep_ms(2);
    //     sleep_us(delaygalvo);
    //     pio_sm_put(pio, sm_x, x_frames[3]); // seamlessly updates
    //     pio_sm_put(pio, sm_y, y_frames[3]); // seamlessly updates
    //     //sleep_ms(2);
    //     sleep_us(delaygalvo);
    // }   
    // printf("NUM_POINTS = %d\n", NUM_POINTS);
    // sleep_ms(2000);
    
    //[2026-11-27] publish what was computed above so getStatus can report it
    api_state.num_points = NUM_POINTS;
    api_state.shape      = shape;

    while (1) {
        for (int i = 0; i < NUM_POINTS; i++) {

            // push precomputed frame
            //pio_sm_put_blocking(pio, sm_x, x_frames[i]);
            //pio_sm_put_blocking(pio, sm_y, y_frames[i]);
            //[2026-11-27] the API can pause streaming without stopping the state machines,
            // so the head holds its last position instead of the scan restarting.
            // The built in test rectangle stands aside while a layer is being scanned.
            if (api_state.galvo_streaming && !gcode_is_running()) {
                pio_sm_put(pio, sm_x, x_frames[i]); // seamlessly updates
                pio_sm_put(pio, sm_y, y_frames[i]); // seamlessly updates
            }
            //pio->txf[sm_x] = x_frames[i];
            //pio->txf[sm_y] = y_frames[i];

            sleep_us(delaygalvo);//

            api_poll();   //[2026-11-27] keep both command FIFOs drained

            //[2026-11-27] when a layer is loaded and started, the interpreter owns the PIO
            if (gcode_is_running())
                run_gcode_frames(pio, sm_x, sm_y);

            //[2026-11-30] The beam must not survive the run that was firing it.
            //
            // run_gcode_frames() gates off when the interpreter reports anything
            // other than a point -- but only because it is still being called.
            // gcode_abort() sets s_running false, so the line above stops calling
            // it, and that laser_apply(false) is never reached: an abortLayer in
            // the middle of a mark left the gate ON. With the red pointer that is
            // invisible; with the RFL-C200A fitted it is a beam left on a
            // stationary spot.
            //
            // Enforced as an invariant on the transition rather than inside
            // abortLayer, so it holds for every way a run can end -- abort, a
            // malformed program, or the buffer running out -- and not just the
            // one that was noticed.
            {
                static bool was_running = false;
                const bool now_running = gcode_is_running();
                if (was_running && !now_running)
                    laser_apply(false, 0.0f);
                was_running = now_running;
            }

            //[2026-11-27] Park the mirrors at a commanded point. One frame per axis is
            // enough: the PIO's pull is non-blocking, so with an empty FIFO it keeps
            // re-shifting the last word and the head simply holds position.
            if (api_state.galvo_position_pending) {
                api_state.galvo_position_pending = false;
                pio_sm_put(pio, sm_x, pack_x_frame(api_state.galvo_position_x_mm));
                pio_sm_put(pio, sm_y, pack_y_frame(api_state.galvo_position_y_mm));
                if (api_state.debugging_base)
                    printf("CPUC: galvo parked at X%.3f Y%.3f\n",
                           api_state.galvo_position_x_mm, api_state.galvo_position_y_mm);
            }
           
        }


        // optional: LED blink

            uint32_t now = to_ms_since_boot(get_absolute_time());
            if (now - led_timer >= 100) {
            gpio_xor_mask(1u << LED_PIN);   // toggle LED
            led_timer = now;
            //printf("rect_x1 = %.1f  ", rect_x1);
            // Somewhere in your loop:
            static int counter = 0;   // persists across calls
            counter++;
            //[2026-11-27] gated: this used to run every sweep and would bury JSON replies
            if (api_state.debugging_base)
                printf("[%d] rect_x1=%.1f  rect_x2=%.1f  rect_y1=%.1f  rect_y2=%.1f  NUM_POINTS=%d\n",
                    counter, rect_x1, rect_x2, rect_y1, rect_y2, NUM_POINTS);

            // read LED state (0 = off, >0 = on)
            // bool led_state = gpio_get(LED_PIN);

            //     if (led_state == 1) {
            //         // LED is off → small square
            //         rect_x1 = 0.0;
            //         rect_y1 = 0.0;
            //         rect_x2 = 40.0;
            //         rect_y2 = 40.0;
            //     } else {
            //         // LED is on → large square
            //         rect_x1 = 0.0;
            //         rect_y1 = 0.0;
            //         rect_x2 = 250.0;
            //         rect_y2 = 250.0;
            //     }
            }

            //[2026-11-30] Fiber-laser power sequencer.
            //
            // The RFL-C200A wants its relays in a definite order -- interlock closed, then
            // main power, then remote on -- with settling between, and the reverse coming
            // down so the interlock is never what interrupts a running supply. The three
            // relays stay individually addressable for bring-up; this is the sequence for
            // normal use.
            //
            // Stepped from the loop rather than slept through in the command handler. The
            // sequence lasts seconds, and blocking here would stall the JSON API for its
            // whole duration -- including whatever asked it to stop.
            //
            // NOTHING HERE EVER EMITS. Every step forces the beam outputs safe first: PWM
            // power to zero and the MOD+ gate low. Powering the laser up is not arming it,
            // and this cannot do the second: Laser_EN belongs to setLaserArmed and to
            // nothing else, and the sequencer refuses to run under an arm anyway.
            {
                static absolute_time_t seq_due;

                if (api_state.laser_seq_request != 0 && api_state.laser_seq_step == 0) {
                    api_state.laser_seq_up      = (api_state.laser_seq_request > 0);
                    api_state.laser_seq_step    = 1;
                    api_state.laser_seq_request = 0;
                    seq_due = get_absolute_time();          // first step runs at once
                }

                if (api_state.laser_seq_step != 0 &&
                    absolute_time_diff_us(get_absolute_time(), seq_due) <= 0) {

                    laser_apply(false, 0.0f);               // every step, not just the first

                    const uint32_t settle_lock = api_state.laser_seq_interlock_ms;
                    const uint32_t settle_test = api_state.laser_seq_selftest_ms;

                    if (api_state.laser_seq_up) {
                        switch (api_state.laser_seq_step) {
                        case 1:
                            // Interlock first: an open interlock is an alarm, not a start.
                            api_state.laser_interlock = true;
                            seq_due = make_timeout_time_ms(settle_lock);
                            api_state.laser_seq_step = 2;
                            break;
                        case 2:
                            // REMOTE_ON (pins 8/9) is the key switch, and section 4.6(b)
                            // requires it CLOSED BEFORE the laser is powered on. The air
                            // switch is the operator's; this dwell is their window to throw
                            // it, plus the 20 s self-test of 4.6(c).
                            api_state.laser_remote_on = true;
                            seq_due = make_timeout_time_ms(settle_test);
                            api_state.laser_seq_step = 3;
                            break;
                        default:
                            // REMOTE_PWRON (pins 10/11) is the START button. Held closed:
                            // 4.6(c) says "close pin 10 and pin 11" and 4.8 never says to
                            // reopen it, unlike the key.
                            api_state.laser_main_power = true;
                            api_state.laser_seq_step = 0;
                            if (api_state.debugging_base)
                                printf("CPUC: laser power-up sequence complete\n");
                            break;
                        }
                    } else {
                        switch (api_state.laser_seq_step) {
                        case 1:
                            // 4.8: beam enable off first (laser_apply above does that every
                            // step), then release START before the key.
                            api_state.laser_main_power = false;
                            seq_due = make_timeout_time_ms(settle_lock);
                            api_state.laser_seq_step = 2;
                            break;
                        case 2:
                            // 4.8(2): "turn off the key switch (disconnect pin8 and pin9)".
                            api_state.laser_remote_on = false;
                            seq_due = make_timeout_time_ms(settle_lock);
                            api_state.laser_seq_step = 3;
                            break;
                        default:
                            api_state.laser_interlock = false;
                            api_state.laser_seq_step = 0;
                            if (api_state.debugging_base)
                                printf("CPUC: laser power-down sequence complete\n");
                            break;
                        }
                    }
                }
            }

            //[2026-12-02] The emission dead-man. This runs before the relays because it is
            // the only thing in this loop that can hurt somebody, and it must run on every
            // pass whatever else is happening -- there is no path through main() that
            // skips it while api_state.laser_test_on is set.
            //
            // Two ways a burst ends by itself. The watchdog ends it when the host stops
            // refreshing: a crash, a closed lid, an unplugged cable, a release packet that
            // never arrived. The cap ends it when the host is still refreshing but has
            // clearly stopped being a person: a stuck button, a wedged repeat. Neither
            // asks anything of the host, which is the point -- a dead-man that needs the
            // host to behave correctly is just a latch with extra steps.
            if (api_state.laser_test_on) {
                const uint32_t now = to_ms_since_boot(get_absolute_time());
                const bool late    = (int32_t)(now - api_state.laser_test_deadline_ms) > 0;
                const bool too_long = (now - api_state.laser_test_started_ms) > LASER_TEST_MAX_MS;
                if (late || too_long) {
                    api_state.laser_test_on = false;
                    json_api_emit(late ? "\"event\":\"laserTestTimeout\",\"reason\":\"hostSilent\""
                                       : "\"event\":\"laserTestTimeout\",\"reason\":\"maxBurst\"");
                }
            }

            // The supply going down underneath a burst also ends it. Nothing should be
            // able to do that while one is running, but "should" is not a guarantee and
            // the cost of checking is one comparison.
            if (api_state.laser_test_on &&
                !(api_state.laser_interlock && api_state.laser_remote_on
                  && api_state.laser_main_power)) {
                api_state.laser_test_on = false;
                json_api_emit("\"event\":\"laserTestTimeout\",\"reason\":\"supplyLost\"");
            }

            // The arm does not outlive the supply either. A relay opening underneath an
            // armed laser would leave getStatus -- and the operator's button -- claiming
            // an arm the hardware has already lost, and the two must never be able to
            // disagree about this one. Announced rather than cleared quietly: an arm that
            // drops itself is news, unlike one the operator cleared on purpose.
            if (api_state.laser_armed &&
                !(api_state.laser_interlock && api_state.laser_remote_on
                  && api_state.laser_main_power)) {
                api_state.laser_armed = false;
                json_api_emit("\"event\":\"laserDisarmed\",\"reason\":\"supplyLost\"");
            }

            // Apply it. Laser_EN arms, MOD+ gates, PWM sets the level -- and coming down
            // they are released in the opposite order to going up, so the gate always
            // closes before the arm is withdrawn and never the other way round.
            //
            // [2026-12-14] Two things want the arm now: the operator's latch, which a job
            // runs under, and a test burst, which arms itself so that a hand-held shot
            // still needs no separate arm. They are OR'd into one wanted level and written
            // in ONE place, which is what keeps that ordering honest. It was not honest
            // while laserTest owned the pin itself: releasing the test button withdrew the
            // arm whatever had set it, and -- the bug this whole latch exists for -- a job
            // that nobody had held the test button for ran with Laser_EN low from end to
            // end. Mirrors scanning, gate toggling, setpoint tracking S, and no light.
            const bool want_arm = api_state.laser_armed || api_state.laser_test_on;

            // Going up: arm BEFORE anything downstream can open the gate.
            if (want_arm && !laser_en_applied) {
                laser_en_applied = true;
                gpio_put(LASER_EN_PIN, LASER_EN_ASSERTED);
                if (api_state.debugging_base) printf("CPUC: laser ARMED\n");
            }

            if (laser_emitting_applied != api_state.laser_test_on) {
                laser_emitting_applied = api_state.laser_test_on;
                laser_apply(laser_emitting_applied,
                            laser_emitting_applied ? api_state.laser_test_power : 0.0f);
                if (api_state.debugging_base)
                    printf("CPUC: laser EMISSION %s\n", laser_emitting_applied ? "ON" : "OFF");
            } else if (laser_emitting_applied) {
                // Power can be moved mid-burst by the slider; the gate stays as it is.
                laser_apply(true, api_state.laser_test_power);
            }

            // Going down: shut the gate, THEN withdraw the arm. The gate is shut here
            // unconditionally rather than left to whoever opened it, because during a job
            // the interpreter re-opens it every frame and a disarm has to win the race it
            // is in. It wins it twice over: the frame after this one may well re-open the
            // gate, but Laser_EN is low by then and an open gate on a disarmed laser is
            // just a logic level. Note that this does NOT stop the job -- the scan runs on
            // dark, and stopping it is a separate button, deliberately.
            if (!want_arm && laser_en_applied) {
                laser_apply(false, 0.0f);
                laser_en_applied = false;
                gpio_put(LASER_EN_PIN, LASER_CTRL_INACTIVE);
                if (api_state.debugging_base) printf("CPUC: laser DISARMED\n");
            }

            // The bench setpoint, applied LAST so nothing above can overwrite it in the
            // same pass -- in particular the disarm path, which zeroes the level on its
            // way out. Gate explicitly false: this parks volts on DB25 12 and nothing
            // else. Pending-flag rather than a continuous write, so it costs one
            // comparison per loop once applied and leaves the outputs alone afterwards.
            if (api_state.laser_setpoint_pending) {
                api_state.laser_setpoint_pending = false;
                laser_apply(false, api_state.laser_setpoint_pct / 100.0f);
                if (api_state.debugging_base)
                    printf("CPUC: bench setpoint %.1f%%\n", (double)api_state.laser_setpoint_pct);
            }

            if (laser_red_light_applied != api_state.laser_red_light) {
                laser_red_light_applied = api_state.laser_red_light;
                gpio_put(LASER_RED_LIGHT_PIN, laser_red_light_applied ? LASER_EN_ASSERTED
                                                                      : LASER_CTRL_INACTIVE);
                if (api_state.debugging_base)
                    printf("CPUC: red guide beam %s\n", laser_red_light_applied ? "ON" : "OFF");
            }

            //[2026-11-27] Relays follow the API rather than a 5 s test toggle, so nothing is
            // energised unless something asks. Each is written only when it actually changes.
            if (galvo_power_applied != api_state.galvo_power) {
                galvo_power_applied = api_state.galvo_power;
                const bool level = galvo_power_applied ? GALVO_RLY_ACTIVE
                                                       : GALVO_RLY_INACTIVE;
                gpio_put(GALVO_NEG_RLY_PIN, level);   // both rails together:
                gpio_put(GALVO_POS_RLY_PIN, level);   // never one without the other
                if (api_state.debugging_base)
                    printf("CPUC: galvo power %s\n", galvo_power_applied ? "ON" : "OFF");
            }

            if (laser_interlock_applied != api_state.laser_interlock) {
                laser_interlock_applied = api_state.laser_interlock;
                gpio_put(LASER_INTERLOCK_RLY_PIN, laser_interlock_applied);
                if (api_state.debugging_base)
                    printf("CPUC: laser interlock %s\n", laser_interlock_applied ? "CLOSED" : "OPEN");
            }

            if (laser_main_power_applied != api_state.laser_main_power) {
                laser_main_power_applied = api_state.laser_main_power;
                gpio_put(LASER_MAIN_POWER_RLY_PIN, laser_main_power_applied);
                if (api_state.debugging_base)
                    printf("CPUC: laser main power %s\n", laser_main_power_applied ? "ON" : "OFF");
            }

            if (laser_remote_on_applied != api_state.laser_remote_on) {
                laser_remote_on_applied = api_state.laser_remote_on;
                gpio_put(LASER_REMOTE_ON_RLY_PIN, laser_remote_on_applied);
                if (api_state.debugging_base)
                    printf("CPUC: laser remote on %s\n", laser_remote_on_applied ? "ON" : "OFF");
            }

    }

}
