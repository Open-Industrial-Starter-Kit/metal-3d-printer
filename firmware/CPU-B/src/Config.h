#ifndef CONFIG_H
#define CONFIG_H

#include <stdint.h>

//PCB
// Installed PCB revision: set exactly one to true. Usable in #if (true/false evaluate to 1/0 in C++).
#define PCB_VERSION_4_7 false
#define PCB_VERSION_4_8 true

#if PCB_VERSION_4_7 == PCB_VERSION_4_8
  #error "Exactly one of PCB_VERSION_4_7 / PCB_VERSION_4_8 must be true"
#endif

//DEBUG
#define DEFAULT_DEBUGGING_BASE 0
#define DEFAULT_DEBUGGING_STATUS 0
#define DEFAULT_DEBUGGING_MACRO_BUFFER 0
#define DEFAULT_DEBUGGING_SD_CARD 1
#define DEFAULT_DEBUGGING_JSON 1
#define DEFAULT_DEBUGGING_EEPROM 1
#define DEFAULT_DEBUGGING_JOB 0
#define DEFAULT_BENCHMARKING 0
#define DEFAULT_BENCHMARK_MINIMUM_MS 1


typedef struct {

  bool debuggingBase;
  bool debuggingStatus;
  bool debuggingMacroBuffer;
  bool debuggingSDCard;
  bool debuggingJson;
  bool debuggingEEPROM;
  bool debuggingJob;
  bool benchmarking;
  int benchmarkMinimumMs;
  char checkChar = '\0'; //this char is used to check if the struct has been initialized or not

}DebuggingSettings;



//GRBL
#define GRBL_RESET_STRING "Grbl 1.1"
#define GRBL_DEFAULT_HOMING true
#define GCODE_RAPID_FEED_RATE_MM_PER_MIN 2000.0f
#define DRY_RUN_FEED_RATE_MM_PER_MIN 3000
#define MAX_WORK_DIMENSION_XY_MM 150.0f
#define MAX_WORK_DIMENSION_Z_MM 70.0f
// Soft limits: OFF.
//
// Every SOFT_LIMIT_* and MAX_WORK_DIMENSION_* value below is Piccola CNC's, inherited
// with this firmware, and none of them describe this machine. Piccola is a 143 x 145 x 70
// mm mill whose work area sits in +X/-Y; this is an LPBF printer with roughly 400 mm of X,
// 200 mm of Y and 92 mm of Z, addressed in negative machine coordinates, plus the A
// reservoir and B recoater axes that have no equivalent on a mill and were never checked
// here at all.
//
// Keeping them was worse than having none. A sliced program's second instruction is its bed
// reference, G53 X-238.5 Y-158.0, which is outside Piccola's X range, so every real job was
// refused at line two -- and on the job path a refusal calls stopJobWithReset() and returns
// without sending the app an error, so the machine stopped dead and said nothing. The
// recoat routine's G53 X-395.5 and its G1 Z0.075 were rejected for the same reason.
//
// The numbers are kept rather than deleted so that what was being enforced stays on the
// record, and so the checks can be switched back on in one place once this machine's
// envelope has been measured. Until then the hard limit switches are the backstop -- all
// five are confirmed working and wired to the correct axis.
//
// Turning this back to true without first replacing the values below would restore the
// silent job kill, so replace them in the same change.
#define SOFT_LIMITS_ENABLED false

#define SOFT_LIMIT_MIN_X_MM 0.0f
// How far a press-and-hold jog may run when the machine has NOT been homed, in mm.
//
// A homed machine jogs all the way to the soft limit, because the distance left is known
// from the live machine position. Unhomed that distance is meaningless, and this firmware
// used to refuse the jog outright -- which on a machine whose homing is not configured
// meant press-and-hold never worked at all. Instead the jog is bounded: one hold travels
// at most this far, the operator can hold again, and the hard limits remain the backstop.
#define JOG_UNHOMED_MAX_MM 100.0f

#define SOFT_LIMIT_MAX_X_MM 143.0f
#define SOFT_LIMIT_MIN_Y_MM -145.0f
#define SOFT_LIMIT_MAX_Y_MM 0.0f
#define SOFT_LIMIT_MIN_Z_MM -70.0f
#define SOFT_LIMIT_MAX_Z_MM 0.0f
#define AUTO_HOMING_ON_STARTUP false
#define AUTO_HOMING_DELAY_MS 1000

//SERIAL
#define SERIAL_CONNECTION_TIMEOUT 2000
#define SERIAL_BUFFER_SIZE 5000
#define USB_BAUD_RATE 2000000
#define CPUA_BAUD_RATE 115200
// 2 Mbaud. The link is a short PCB trace through the 10R series resistors R90/R91, so
// signal integrity is a non-issue at a 500 ns bit time, and the RP2350 PL011 divides
// clk_peri down to this cleanly (max is clk_peri/16, several Mbaud).
#define CPUC_BAUD_RATE 2000000

// CPU-C link: UART1 on GP4 (TX) and GP5 (RX), reaching CPU-C's GP1 (RX) and GP0 (TX)
// through the 10R series resistors R90/R91.
// Serial2 defaults to GP8/GP9 on the Arduino-Pico core, and on this board those are the
// RS-422 transceiver lines GM490_DI/GM490_DO -- driving them would put two drivers on one
// net -- so the pins MUST be set before begin().
// NOTE: the schematic marks GP36/GP37 (the SDS011 dust sensor) as UART1 as well. Only one
// of the two can be the hardware UART1; this link claims it, so the dust sensor will need
// a PIO software serial port.
#define CPUC_UART_TX_PIN 4
#define CPUC_UART_RX_PIN 5

// Streaming a layer from the SD card to CPU-C. The payload limit keeps each chunk inside
// CPU-C's 2048 byte line buffer with room for the JSON wrapper; the gaps give CPU-C time to
// split and copy a chunk before the next arrives.
#define CPUC_CHUNK_PAYLOAD_CHARS 1700
// How long to wait for CPU-C's acknowledgement of one chunk before giving up on
// the transfer, in ms. CPU-C answers every `lcl` chunk with bytesRemaining, so
// the stream is paced by that ack rather than by a fixed delay -- the same shape
// as waitForOk on the GRBL link. Generous: a chunk is ~1.7 KB and CPU-C may be
// mid-frame-push when it arrives.
#define CPUC_CHUNK_ACK_TIMEOUT_MS 2000
// Serial2 drove an external WiFi module. Not fitted on this board:
// GP8/GP9 are the RS-422 transceiver GM490_DI/GM490_DO.
// The distance laser sensor is not fitted either, and its old UART pins
// GP4/GP5 are the serial link to CPU-C. Its direction pin is parked on a
// spare so nothing drives SPI1_SCK_B.
#define LASER_SENSOR_OLD 0
#define LASER_SENSOR_NEW 1

// Settle time around the RS485 direction switch. SoftwareSerial writes block, so the last bit is
// already out when postTransmission runs; on a HardwareSerial port a flush() would be required there
// first or the CRC bytes get cut off.
// Laser edge probe — coarse scan (streaming G90 increments)
// Laser edge probe — fine scan (single continuous slow pass with feed-hold stop)

// Height map (laser-based, relative measurements)
//
// LINE SCAN is the active acquisition mode: one G1 per grid row while the laser is polled
// reinstate the old point-by-point scan (stop, settle, average 3 reads); both code paths are kept in

// Coarse/fine now set the ROW PITCH (Y) and the cell width (X). The sample interval ALONG a row is
// set by the Modbus read rate, not by this: ~0.075 mm at 300 mm/min with a ~15 ms read, so every cell
// collapses tens of independent reads rather than the 3 the legacy scan took.
// Sized for the machine envelope (SOFT_LIMIT_MAX_X_MM 143 mm, -SOFT_LIMIT_MIN_Y_MM 145 mm) at the
// finest pitch: ceil(145 / 2) + 1 = 74 points per axis. 96 leaves headroom down to a ~1.5 mm pitch and
// have) cost 156 KB of permanently reserved RAM.
// Positioning feed rate between rows and for the return move.
// Row scan feed rate. Deliberately slow: the along-row sample spacing is (read time * feed), so this
// is what buys the samples each cell averages over. At 200 mm/min and a ~19 us Modbus read that is
// ~0.065 mm between samples, about 30 per 2 mm cell. Lower it further to trade scan time for a
// quieter map; the scan duration scales inversely.
// Per-cell statistics. Samples binned into one grid cell are sorted, trimmed by
// makes a cell stable: a specular glint or a dropout lands at an extreme and is discarded outright,
// where a plain mean would drag the cell toward it and lift the tool off the work.
// valid neighbours over this many propagation passes. The legacy scan instead copied the previous
// point's value, which silently produced a flat patch that looked perfectly plausible in the 3D view;
// How far the job XY zero may move before the map is dropped as stale. The map is anchored in job
// coordinates, so any real re-zero slides it off the material; this only exists to absorb the noise
// floor of re-parsing the same WCO out of consecutive GRBL status reports, which is none in practice.
// How far the job's toolpath may poke outside the scanned rectangle before startJob refuses to run
// with compensation. Only absorbs float rounding: when the map is anchored on the file's own bounds
// the two rectangles match exactly, and any real gap means the map is over the wrong area.
// A scan refuses to start unless its first reading sits this close to the middle of the sensor's
// range. The sensor spans about +/-30 mm and the reading tracks Z about 1:1, so requiring
// |reading| <= 25 leaves ~5 mm of headroom at BOTH ends for the surface's own variation. Scanning
// near a range limit is what makes isolated cells read wildly wrong while the rest of the map looks
// perfectly fine -- with Z homed the sensor already reads -25.4, i.e. straight at the edge.
// To satisfy it, jog Z until the laser reads near 0 (roughly 25 mm down from Z home) before scanning.
// A cell whose post-trim spread exceeds this is counted as noisy and reported. A cell spans only a
// couple of mm, so real surface variation inside one is microns; anything this wide is the sensor
// failing to resolve that spot. The COUNT is what matters diagnostically: a handful of noisy cells
// clustered at the scan edge is the scan overhanging the stock, while noisy cells spread across the
// middle is the sensor struggling with the material itself.
// The Z datum is measured STANDING STILL at job XY zero before the sweep starts, this many reads
// It used to be taken from the map's own origin cell, which is a half-width row end carrying about
// half the samples of any other cell -- the weakest cell in the map, acting as the reference for
// every value in it. Measuring at job zero also means Z is touched off at job zero, where the
// operator naturally would, instead of at a corner they have to look up.

// Position tolerance (mm) for confirming the head has ARRIVED before sampling / before starting a row.
// Guards against acting on a stale "Idle" status; in line scan mode a stale Idle would start the row
// timing clock before the head is at the row start and skew every dead-reckoned X in that row.
// Post-scan outlier filter: a cell that deviates from its 8-neighbour median by more than this is
// treated as a spike (reflective copper, trace edge, bad read) and replaced with that median.
// Deliberately loose. Spike rejection has moved INTO the cell: every cell is already a trimmed mean of
// tens of readings, which discards glints and dropouts at the source, where this filter can only
// second-guess a finished cell against its neighbours and would flatten real surface features
// (steps, edges, wood grain, a warped board's curvature) if set near the noise floor. At 0.5 mm it
// only catches a catastrophically wrong cell that survived the per-cell trim. Lower it towards
// ~0.05 mm to have it police the map aggressively; set to 0 to disable the filter entirely.

// Point cloud scan (laser-based, absolute work coordinates saved to SD as PLY)
// Row sweep feed rate. Sets the along-row point spacing, since that is (Modbus read time * feed):
// ~0.065 mm at 200 mm/min. Lowered 300 -> 200 to match the height map sweep and give a denser, quieter
// cloud; scan duration scales inversely.

//timers
// Watchdog window for the USB serial client. ANY incoming serial byte resets it
// (readFromUSB refreshes serialLastApiPingMs on every byte), so gcode/status polls/
// commands all count as keep-alive, not just SERIAL_PING. Raised 2500->10000 so a
// quiet gap (SD-card job with no polling, or a slow move while the streamer waits for
// buffer space) no longer trips a spurious safety pause.
#define SERIAL_API_PING_TIMEOUT_MS 10000
#define WEBSOCKET_API_PING_TIMEOUT_MS 5000
// Press-and-hold jogging keep-alive: the app streams incremental "jog" steps while the
// button is held and sends "jogCancel" on release. If no jog activity is seen for this
// long (lost release message or dropped link), the firmware auto-cancels the jog (0x85).
// Keep this comfortably above the app's jog-step streaming interval to avoid false stops.
#define JOG_KEEPALIVE_TIMEOUT_MS 350
#define FILE_TRANSFER_CHUNK_TIMEOUT_MS 5000
#define FILE_DOWNLOAD_CHUNK_TIMEOUT_MS 25000
// startFileDownload only counts the file's lines (for totalFileLines) when the file is at most this
// big. Counting reads the whole file in one blocking loop (about 2 s per MB), during which USB and
// WebSocket are not serviced; 32 KB keeps that under ~70 ms. Bigger files reply with
// totalFileLines = 0 (unknown) and clients use downloadedBytes / fileSize for progress instead.
#define DOWNLOAD_LINE_COUNT_MAX_FILE_SIZE_BYTES 32768L
// How many times a download chunk's SD read is retried before the transfer is
// aborted. This covers transient SD glitches and is safe because readDownloadChunk
// only fails before advancing the file position.
#define DOWNLOAD_CHUNK_READ_MAX_ATTEMPTS 3
// On a WebSocket send failure the chunk is NOT re-sent in place (that handshake is
// non-idempotent and re-issuing it back-to-back desyncs the link). Instead the
// download file is rewound to the start of the chunk so the client can re-request
// it on a fresh call. This caps how many consecutive send failures are tolerated for
// the same chunk before the whole transfer is abandoned, to bound a dead link.
#define DOWNLOAD_CHUNK_SEND_MAX_FAILURES 5

//BUFFERS
#define LINE_BUFFER_CHARACTERS 5000
// Longest line expected from CPUA. grblHAL status reports with 4 axes go past 100 characters when
// the periodic WCO:/Ov: fields are appended, so keep plenty of margin.
#define CPUA_LINE_BUFFER_CHARACTERS 256
#define MACRO_BUFFER_LINES 100
#define MACRO_LINE_BUFFER_CHARS 200
#define MACRO_SPEED_SLOW "G1 F250"
#define MACRO_SPEED_MEDIUM "G1 F500"
#define MACRO_SPEED_FAST "G1 F1000"
#define FILE_CHUNK_LINES_BUFFER 5000
#define DOWNLOAD_FILE_CHUNK_BUFFER 1500



//EEPROM
#define EEPROM_SIZE 2048

//NETWORK
// This machine has no radio. The network transport is a WIZnet W5500 on SPI0.
// Every line reaches it through a 0 ohm link, all of them populated on the
// boards in hand, read off sheets 1 and 3 of MetalPrinter_V2_Schematic.pdf:
//
//   W5500       link   CPU-B net     GPIO
//   Eth_MOSI    R3     SPI0_TX_B     19
//   Eth_MISO    R4     SPI0_RX_B     16
//   Eth_SCLK    R5     SPI0_SCK_B    18
//   Eth_CSN     R7     SPI0_CS_B     17
//   Eth_INTN    R8     GPIO21_B      21
//   Eth_RSTn    R9     GPIO20_B      20
//
// That is the WIZnet W5500-EVB-Pico pinout, which is why the core's own
// driver takes it as Wiznet5500lwIP(17, SPI, 21) with nothing remapped.
// The SD card is on SPI1, so the two buses never contend.
#define ETHERNET_MISO_PIN 16
#define ETHERNET_CS_PIN 17
#define ETHERNET_SCK_PIN 18
#define ETHERNET_MOSI_PIN 19
#define ETHERNET_RST_PIN 20
#define ETHERNET_INT_PIN 21
// W5500 datasheet 5.5.1: RSTn must be held low for at least 500 us, and the
// internal PLL needs about 1 ms after release before the chip answers on SPI.
#define ETHERNET_RESET_LOW_US 600
#define ETHERNET_RESET_SETTLE_MS 2
// The W5500 is specified to 80 MHz on SPI; 20 MHz is far inside that and
// matches the order of the SD card's 18 MHz on the other bus.
#define ETHERNET_SPI_MHZ 20
// Presence check. VERSIONR sits at 0x0039 in the common register block and the
// silicon hardwires it to 0x04, so it is the one register whose value cannot
// be anything else. The control byte selects that block, a read, and variable
// length mode, which is what the driver itself uses.
#define ETHERNET_VERSION_REGISTER 0x39
// PHYCFGR, 0x002E in the same block. Bit 0 LNK, bit 1 SPD, bit 2 DPX,
// bits 5-3 OPMDC, bit 6 OPMD, bit 7 RST. Out of reset it reads OPMDC 111,
// "all capable, auto-negotiation enabled", which is what this board wants;
// 110 would be power-down, and that is worth being able to see.
#define ETHERNET_PHY_CONFIG_REGISTER 0x2E
#define ETHERNET_VERSION_CONTROL_BYTE 0x00
#define ETHERNET_VERSION_EXPECTED 0x04
// INTn is open drain and idles high. Its only pull-up is R123, 4.7K, and that
// resistor sits on 3V3E -- the Ethernet rail, gated by the P2 jumper. So the
// pin reads the state of that rail before anything has been asked to raise an
// interrupt, which is what initEthernet() uses it for.
#define ETHERNET_INTERRUPT_SETTLE_MS 2

// Interrupt-driven vs polled packet handling.
//
// FALSE (polled) is the default, and it is not a performance compromise: the core
// registers handlePackets() in its 20 ms async pump only when there is NO IRQ pin
// (LwipIntfDev::begin, "if (_intrPin < 0)"), and handlePackets() drains every
// pending frame per call -- so polling costs latency, not throughput, and 20 ms is
// nothing against a 100 ms status poll.
//
// Two reasons it is the default rather than the fallback:
//  1. In interrupt mode the ONLY thing that moves received frames into lwIP is the
//     GP21 IRQ, so anything that leaves that pin's interrupt-enable bit cleared
//     makes the board deaf while transmit keeps working -- exactly the signature
//     seen on 2026-12-08 (linkUp true, 100BASE-TX full duplex negotiated, which
//     itself proves the analogue RX path, and packetsReceived frozen at 0 through
//     deliberate broadcast traffic).
//  2. The W5500's INTn is active LOW and LEVEL triggered. With 3V3E dead the line
//     is held asserted forever and CPU-B never returns to loop() -- that is how an
//     unfitted P2 jumper bricked the board into needing BOOTSEL. Polled mode cannot
//     do that.
// TRUE is the default because it is the configuration that was proven to carry
// traffic end to end on 2026-12-08 (DHCP lease, pings replying, lwIP's receive
// counter in the hundreds). Polled mode was tried on 2026-12-08 against the
// receive fault described below and made no difference, so the reasoning above is
// a reason to prefer polled mode on its own merits, NOT a diagnosis of anything --
// flip it to false to test that path, but it fixes nothing known.
// Back to true, 2026-12-08. It was briefly set false on the theory that the W5500's
// level-sensitive INT was storming during setup() and wedging the board. That theory is
// dead: the board was not hanging in initEthernet() at all -- the firmware's own
// skip-after-failed-bringup check was firing on a false WDT_RESET reading, because
// `picotool reboot` and a PlatformIO upload both reset the chip through the watchdog
// hardware. Interrupt mode is the configuration proven to carry traffic, so the unjustified
// change is reverted rather than left in.
// FALSE, and this time for a measured reason rather than a guess.
//
// With an interrupt pin, eth.begin() attaches a **level-triggered, active-LOW** handler and
// then re-enables interrupts while still inside begin(). If the W5500 already has a frame
// waiting -- which on a live LAN it does, because begin() has just opened the MACRAW socket
// -- INT is already low, the ISR re-enters forever and begin() never returns. The stage
// beacon pinned it precisely: "stopped in: initEthernet after 0 loop iterations", repeatably,
// on a busy LAN and never on a dead link.
//
// Polled mode was tried once before and dismissed because RX stayed at 0. That dismissal was
// wrong: serviceEthernet() only called sys_check_timeouts() and never drained the chip, so
// nothing was emptying it. It now calls eth.handlePackets() every loop, so polled mode has a
// reader. See serviceEthernet().
// TRUE again, 2026-12-08, because the reason for setting it false collapsed.
//
// It went false on the theory that eth.begin() attaches a level-triggered active-LOW handler
// and storms inside begin() on a busy LAN. The beacon did say "stopped in: initEthernet",
// repeatably -- but it said that in POLLED mode too, so the interrupt was never the cause.
// The real cause was the SPI clock being set to 20 Hz instead of 20 MHz (see
// initEthernet()), which made every driver frame read take seconds.
//
// With the clock fixed, interrupt mode is the library's intended path: it does not register
// the core's background packet handler, and the ISR only masks the GPIO and defers the work
// to the async context. Polled mode is left in as a switch, not a recommendation.
#define ETHERNET_USE_INTERRUPT true

// How long getEthernetRegisters holds the lwIP lock while sampling S0_RX_RSR.
// Holding it is the point: the driver cannot consume frames meanwhile, so anything
// arriving on the wire has to accumulate in the chip's own RX buffer. A max of 0
// over this window, with traffic known to be on the wire, means the W5500 is not
// receiving -- which is a different fault from the driver mishandling frames.
#define ETHERNET_RX_PROBE_MS 1500

// Bytes lifted off the socket per serviceNetworkApi() pass. The read runs with the
// lwIP lock held, so this bounds how long that lock is held; whatever is left is
// taken on the next pass. 256 is far more than a command line and far less than a
// stall worth worrying about.
#define NETWORK_READ_CHUNK_BYTES 256

// --- Bring-up instrumentation, added 2026-12-08 ------------------------------
// CPU-B wedges after a while on a live LAN: USB CDC keeps enumerating (that runs
// from an IRQ) while the application stops answering, and recovery needs the
// BOOTSEL button and a power cycle. It happens with the build that had already
// served a full TCP test, so it is not specific to any one change, and guessing at
// it twice has cost three button presses. These two turn guessing into measurement.
//
// The watchdog turns a hang into a self-reboot, so the board comes back on its own.
// CAVEAT, and it matters: operations that block longer than the timeout -- hashing a
// multi-megabyte upload, counting the lines of a big file -- will trip it, because
// nothing feeds the watchdog inside those loops yet. Do not run a large file transfer
// with this enabled until kicks are added there.
#define CPUB_WATCHDOG_ENABLED true
#define CPUB_WATCHDOG_TIMEOUT_MS 8000
// The watchdog is armed at the START of setup(), not the end, because the hang that
// prompted it happens *inside* setup() -- in or just after initEthernet(). Armed last it
// could never fire, which is why the board had to be recovered with the button instead of
// rebooting itself. setup() does genuinely slow work (SD init, sensor warm-up), so it gets
// its own longer timeout and feeds the watchdog between steps.
#define CPUB_WATCHDOG_SETUP_TIMEOUT_MS 8000
// Boot once with Ethernet left off if the previous boot died while bringing it up.
// Otherwise a hang inside initEthernet() reboots into the same hang forever and the board
// never comes back at all.
//
// This deliberately does NOT key off getResetReason(). Both `picotool reboot` and a
// PlatformIO upload reset the chip *through the watchdog hardware*, so a perfectly normal
// software reboot can report WDT_RESET -- which would make this skip Ethernet forever and
// look exactly like a hang that had been fixed. Instead a marker is written to RAM that
// survives a reset, immediately before initEthernet(), and cleared immediately after. Seeing
// it still set at boot is direct evidence that the previous boot did not get through, with
// nothing inferred.
#define ETHERNET_SKIP_AFTER_FAILED_BRINGUP true
#define ETHERNET_BRINGUP_MARKER_MAGIC 0x5742554Eu   // "WBUN"

// Which part of setup()/loop() was executing when the board last stopped. Written to RAM
// that survives a reset, so after the watchdog reboots the board it can say where it died
// instead of leaving it to be guessed. Bring-up instrumentation; remove with the watchdog.
#define CPUB_STAGE_TRACKING_ENABLED true
#define CPUB_STAGE_MARKER_MAGIC 0x53544731u   // "STG1"

// Most bytes readFromCPUC() will consume in one loop() pass. The drain loop was
// `while(available > 0)`, which at 2 Mbaud lets CPU-C feed bytes as fast as they are
// consumed: the loop never exits, loop() never comes back round, and the watchdog reboots
// the board. Same reasoning as the lwIP driver's own 10-packet starvation cap. Whatever is
// left stays in the UART buffer and is taken on the next pass.
#define CPUC_DRAIN_MAX_BYTES_PER_LOOP 512
// Reported at boot and in getStatus. RP2350 reset-reason decoding is marked untested
// in the core, so treat it as a strong hint, not proof -- but it separates the cases
// that matter: WDT_RESET says the application hung, BROWNOUT_RESET or GLITCH_RESET
// says the fault is power, not software, which after the R17 rework is worth ruling
// out before any more firmware theories.
//
// Lets the TCP/UDP server be taken out without touching code, to answer the one
// question that bisects this: does CPU-B survive on a live LAN with the W5500 link
// and DHCP up but nothing listening?
#define NETWORK_API_ENABLED true

// Bytes coming back from CPU-A and CPU-C are mirrored to a network client a whole
// line at a time, not a byte at a time: one locked lwIP call per line instead of per
// byte. The buffer only has to hold a line, and a longer one is flushed in pieces.
#define NETWORK_MIRROR_BUFFER_CHARS 1024

// Whether CPU-A's passthrough output is mirrored to a network client as well as to USB.
//
// FALSE, and not a timid default. CPU-A is polled for status continuously, so mirroring it
// streams grbl chatter at a network client that never asked for it, fills the one socket,
// and then starves the JSON replies the app is actually waiting on -- which the app sees as
// a dead link, so it drops and reconnects. CPU-C is different and stays mirrored: that is
// how `"target":"cpuc"` replies and the layerComplete / programComplete / jobAborted events
// get back, so it carries protocol, not chatter.
//
// The USB console mirror is unchanged. Turn this on to watch grbl over the network, knowing
// it competes with the control traffic.
#define NETWORK_MIRROR_CPUA_PASSTHROUGH false

// How the interface takes its address. When a static address and a port become
// settings they belong in EEPROM -- but note that every EEPROM region is addressed
// as a running sum of the ones before it, so a new block has to be appended at the
// end or everything already stored on a board shifts and is invalidated. Until then
// this is a compile-time choice, and getNetworkStatus reports it as `dhcp` so the
// app is never guessing which one is in force.
//
// false selects the static address below. DHCP is the better default on a desk and
// the worse one on a machine: a printer that moves to a new lease is a printer the
// app cannot find, and on a powerline or similar bridged link a DHCP server that
// never answers leaves the board at 0.0.0.0 with a perfectly healthy PHY link.
#define ETHERNET_DHCP false

// Used only when ETHERNET_DHCP is false, and only through config(), which the
// library requires BEFORE begin(): it reads static-or-DHCP from whether the address
// it was handed is zero, and refuses a config() once the interface has started.
//
// Written as bare comma-separated octets so each one expands straight into an
// IPAddress(a,b,c,d) constructor at the call site.
//
// Keep the address OUTSIDE the router's DHCP pool, or a lease handed to some other
// device will collide with it. A FRITZ!Box serves .20-.200 by default, which puts
// .210 above the pool and clear of the .255 broadcast address.
#define ETHERNET_STATIC_IP      192,168,178,210
#define ETHERNET_STATIC_GATEWAY 192,168,178,1
#define ETHERNET_STATIC_NETMASK 255,255,255,0
#define ETHERNET_STATIC_DNS     192,168,178,1

#define NETWORK_CHECK_DELAY 100

// --- The network control API -------------------------------------------------
// CPU-B serves the same newline-delimited JSON protocol it serves on USB, over
// TCP. Nothing about the protocol changes: readFromNetwork() assembles lines the
// way readFromUSB() does, and sendJsonResponse() picks the transport from
// currentInputSource. Both transports can be live at once.
#define NETWORK_API_TCP_PORT 8888
// Exactly ONE client at a time, by decision. Over USB that was physically
// guaranteed; over TCP it is not, and two operators commanding a 200 W laser
// is not a failure mode worth having. A second connection is told why and
// closed. Backlog 1 so lwIP stops queueing more than one pending client.
#define NETWORK_API_MAX_CLIENTS 1
#define NETWORK_API_BACKLOG 1
// Discovery. The app broadcasts a serialPing to this UDP port and CPU-B answers
// with its address, so the operator does not have to type an IP that DHCP can
// move. Same discriminator the serial probe already uses ("from":"cpub"), so
// the host-side logic is shared.
#define NETWORK_DISCOVERY_UDP_PORT 8889
#define NETWORK_DISCOVERY_PACKET_MAX 256
// The client watchdog is shared with USB and is NOT per-transport: any byte from
// any transport is a keep-alive (see SERIAL_API_PING_TIMEOUT_MS). A TCP client
// going away therefore does not pause a running job instantly -- the 10 s timer
// does it, exactly as a USB unplug always has. That keeps "both transports
// connected" from needing any special case.



//Sync actions
//definition of the struct that will keep track of the sync actions
#define SYNC_ACTION_CHARS 50

typedef struct {

  char type[SYNC_ACTION_CHARS];
  float positionX;
  float positionY;
  float positionZ;
  float positionRange;
  int pollingInterval;

} SyncAction;

//CPUA
#define DEFAULT_ENABLE_CPUA_PASSTHROUGH true
#define DEFAULT_INITIAL_HOMING false

//IO - Control Board V2 CPU-B.
// The RGB LED is on GP31/GP32/GP33 here (LED_R, LED_G, LED_B).
#define RED_LED_OUTPUT_PIN 31
#define GREEN_LED_OUTPUT_PIN 32
#define BLUE_LED_OUTPUT_PIN 33
#define BLINK_LED_PIN 25
// The axis enable mirrors, the laser sensor enable and the input monitor
// belong to CNC router hardware that this machine does not have. They are
// parked on pins the Control Board V2 leaves spare (BGPn / GPIOn_B) so the
// code that still writes them cannot fight the Ethernet, SPI1 or RS-485
// nets that sit on their original pins.
#define ENABLE_X_PIN 41
#define ENABLE_Y_PIN 3
#define ENABLE_Z_PIN 10
#define ENABLE_A_PIN 11
#define LASER_SENSOR_ENABLE_PIN 43
#define SPINDLE_RLY_MIRROR_PIN 7
#define POWER_RLY_MIRROR_PIN 6
#define INPUT_MONITOR_PIN 45


//Spindle
// see enum SpindleType in Constants.h). Exposed read-only through the JSON API
// (getSpindleType); the calling application takes further actions based on it.

// Read-only G53 Y target used by the move-to-rotary-position macro, per spindle variant.
#define MOVE_TO_ROTARY_Y_24V -60.78f
#define MOVE_TO_ROTARY_Y_48V -55.442f  // Brushed 48V

//Current sensor (U2 = INA220AIDGSR, register-compatible with the INA219)
// --- Chamber oxygen sensor, DFRobot SEN0465 ----------------------------------
// Its own I2C bus: I2C1 on GP34/GP35, the header the PCB labels for it, separate
// from the current monitor's I2C0 on GP12/GP13. The pins are not interchangeable
// -- RP2350 fixes I2C1 to SDA where (pin % 4) == 2 and SCL where it is 3, which
// 34 and 35 satisfy and most other pairs do not.
#define O2_SENSOR_SDA_PIN 34
#define O2_SENSOR_SCL_PIN 35
#define O2_SENSOR_I2C_CLOCK 100000

// The address is set on the sensor itself, and DFRobot's own documentation gives
// different factory defaults in different places (0x74 and 0x77 both appear), so
// the address is FOUND rather than assumed: the series lives in 0x60-0x7F and the
// bus is scanned across it once, then the hit is remembered.
// Scanned across the whole standard 7-bit range rather than only the 0x60-0x7F
// the series is documented to use: a sensor answering outside it would otherwise
// be reported as absent, which is the one wrong answer worth ruling out first.
#define O2_SENSOR_ADDR_FIRST 0x08
#define O2_SENSOR_ADDR_LAST  0x77

// The sensor speaks a 9-byte UART-style frame tunnelled over I2C, after a leading
// register byte of 0. Reading is one command: "give me everything".
#define O2_SENSOR_FRAME_LEN 9
#define O2_SENSOR_REGISTER 0x00
#define O2_SENSOR_FRAME_HEAD 0xFF
#define O2_SENSOR_FRAME_ADDR 0x01
#define O2_SENSOR_CMD_GET_ALL_DATA 0x88
// Gas type byte for oxygen, so a sensor of a different gas on the same header is
// reported as what it is instead of being read as oxygen.
#define O2_SENSOR_GAS_TYPE_O2 0x05

#define CURRENT_SENSOR_SDA_PIN 12
#define CURRENT_SENSOR_SCL_PIN 13
#define CURRENT_SENSOR_I2C_ADDRESS 0x40
// U2 reads the low-side shunt in the 24 V input return, so what it measures is
// the WHOLE board's input current: derived rails, lights, fans, every relay
// coil, and the 24 V laser diode on J31 whenever Laser1_Relay is closed.
// That shunt is R18 in PARALLEL with R235, 0.02 R / 3 W each, so 0.01 ohm and
// 6 W -- not the 0.02 ohm the board documentation used to claim. Every
// calibration preset in Adafruit_INA219 is worked out for a 0.1 ohm shunt, so
// getCurrent_mA() comes back a tenth of the real current; scale it by the
// ratio of the two. setCalibration_32V_2A() keeps the +/-320 mV PGA range,
// which across 0.01 ohm spans +/-32 A -- the whole 10 A input rating -- at
// 1 mA per bit once scaled.
#define CURRENT_SENSOR_SHUNT_OHMS 0.01f
#define CURRENT_SENSOR_LIBRARY_SHUNT_OHMS 0.1f
#define CURRENT_SENSOR_READING_SCALE (CURRENT_SENSOR_LIBRARY_SHUNT_OHMS / CURRENT_SENSOR_SHUNT_OHMS)

//TIMINGS
#define START_DELAY 1500 //this delay is needed to allow other devices of the PCB to boot correctly
#define LASER_SENSOR_ENABLE_RESPONSE_DELAY_MS 1500
#define LED_BLINK_INTERVAL 750
#define ASK_STATUS_INTERVAL 200

//Probe Z0 macro (probeSetJobZ0Macro)
//Default touch-point offset: the probed surface is defined as this work Z (touch
//this define is only the factory default used when nothing is stored yet.
//After probing, the macro retracts to (offset + this margin) mm.

//Spindle
// Floor for the spindle OVERRIDE, in RPM of actual spindle speed.
//
// GRBL scales the programmed S word by the override percentage and then clamps the result to $31
// (1500 rpm as this machine's CPUA is built), which is well under the speed this spindle holds
// cleanly. It does not stall politely down there -- it loses torque, and the first place that shows
// is the cut. An override step that would land under this is therefore refused outright, so the
// override cannot take the spindle below it whatever S the job asked for.
//
// The floor is a percentage that MOVES with the job: at S12000 the override may go down to 25%, at
// S4000 only to 75%, and at or below this RPM it may not be reduced at all.
//
// This governs the OVERRIDE only. A job that programs S below this still runs at what it asked for
// -- that is the job's decision and GRBL's $31 clamp; the override simply cannot make it worse.
// Spindle recycle step pacing: the DROP (down to floor) uses a shorter interval, the
// RAMP (back up to target) a longer one.
// On resume: motion restarts ('~') and the spindle restarts at full at once,
// then the override is paced DOWN to this floor and back UP to the captured
// target ("recycle"), so the override ends explicitly driven to 100%.
// After the recycle ramp reaches the target override, the resume enters a closed-loop
// CONFIRM stage: it verifies GRBL actually reports the spindle override at target (the
// "Ov:" status field) and, if GRBL is short/over by a full coarse step (a coalesced or
// dropped override byte), nudges it back toward target. Once GRBL is read at target, the
// resume waits this settle time before completing, so it ends reliably at max speed.
// Safety bound so CONFIRM can never hang if GRBL never reports the target (e.g. it stops
// emitting the "Ov:" field). After this long the resume completes anyway.
// Resume feed (motion) ramp: the spindle takes time to reach RPM after a resume, so motion
// must not cut at full feed meanwhile. grblHAL does NOT honor feed-override changes during
// HOLD, but it DOES honor them while moving, and the value persists through a hold. So the
// API pause ramps the feed override DOWN to the floor BEFORE holding; motion then resumes at
// that low feed and this ramp brings it back up while the spindle spins up. (If feed is not
// already low at resume — e.g. a door/watchdog pause that held immediately — the resume ramp
// drops it first, then ramps up, as a fallback.)
#define RESUME_FEED_START_PERCENT 10     // feed override floor; the API pause drops to this BEFORE holding
#define RESUME_FEED_DROP_STEP_MS 20      // fast pacing of the feed-override drop (one -10% per step)
#define RESUME_FEED_RAMP_TOTAL_MS 6000   // time to ramp feed override from floor back up to target
// A spindle ramp triggered by an M3 IN A JOB first lets GRBL's planner drain, so the machine is
// stopped while the spindle comes up and motion only restarts once it is at speed. An "ok" means a
// line was accepted, not executed, so without this the queued moves keep running through the ramp.
// Bounded: the job is held while it waits, so a machine that never reports Idle (alarm, stalled
// status feed) must not strand it -- after this long the ramp proceeds regardless.

// After the LAST ramp step is sent, hold the job for this long before letting motion resume. GRBL
// acknowledges an "M3 S..." as soon as it accepts it, but the spindle still needs physical time to
// reach that speed -- so without this the job restarted the instant the final S was queued, with the
// spindle still climbing. Raise it if the spindle is slow to settle at its top speed.


//Json
#define DEFAULT_ENABLE_JSON_RESPONSE 1
// One fixed buffer serves every JSON response (200-odd call sites serialise into
// it). 8192 was not enough: a `fileList` with 44 files on the card measured past
// it and went out truncated mid-object, unparseable, with no error -- which is
// how a full card turned into "the file browser is empty".
//
// 32768 holds roughly 200 files. It is static RAM, and the board has room: the
// build sits at 23% of 524 KB, so the extra 24 KB costs about 4.5 points.
//
// It is still a wall, just a further one. sendJsonResponse() now refuses to emit
// a truncated response, so the next time it is reached it says so.
#define JSON_BUFFER_SIZE 32768

//Machine name
#define MACHINE_NAME_MAX_CHARS 30

//Tool length probe
// Reference Z: machine Z coordinate of the probe plate top surface when resting on the bed,
// measured with a zero-length reference (bare collet).

typedef struct {

  bool enableJsonResponse;
  char checkChar; //this char is used to check if the struct has been initialized or not

} JsonSettings;







//Machine usage tracking (read-only meter persisted to a hidden SD file)
// Hidden via a leading-dot filename — the SD listing API already skips dot files,
// so it never appears in the user's file list / download / delete API.
#define USAGE_LOG_FILENAME ".usage"
#define USAGE_FLUSH_INTERVAL_MS 300000UL   // persist to SD every 5 minutes
#define USAGE_RECORD_MAGIC 0x414B5553UL    // "AKUS"
#define USAGE_RECORD_VERSION 2

// Persisted usage record. The file stores two of these back-to-back (slot A/B);
// each flush writes the inactive slot so a torn write can never destroy the last
// good record. On boot the valid record (CRC32 ok) with the highest sequence wins.
typedef struct {

  uint32_t magic;            // USAGE_RECORD_MAGIC
  uint16_t version;          // USAGE_RECORD_VERSION
  uint16_t reserved;         // padding / future use
  uint32_t sequence;         // monotonic write counter; higher = newer
  uint32_t powerOnSeconds;   // total time powered on
  uint32_t runSeconds;       // total time machineStatus == Run
  uint32_t spindleSeconds;   // total time the spindle was spinning
  uint32_t jobCount;         // total number of jobs launched (lifetime)
  uint32_t crc32;            // CRC32 over all preceding bytes of this struct

} UsageRecord;

//Job history log — full history kept across multiple hidden, rotated SD files.
// Each file holds exactly JOBS_PER_LOG_FILE jobs and is named by its 1-based job
// range, e.g. ".jobs_1-100", ".jobs_101-200", ... (leading dot => hidden, excluded
// from the file-list API). Each line is "<startTime>,<jobFileName>". Keeping each
// file small bounds the FAT append cost so launches stay fast no matter how many
// jobs have run in total.
#define JOBS_PER_LOG_FILE 100
#define JOB_LOG_FILENAME_PREFIX ".jobs_"
#define JOB_LOG_FILENAME_CHARS 40
// Upper bound for one full log file: JOBS_PER_LOG_FILE * (~24 start time + ',' +
// 99 max file name + '\n'). Used to size the read buffer for getJobHistory.
#define JOB_LOG_FILE_MAX_BYTES 13000

//Sync actions, those are the actions that need to be executed in sync specific machine positions
#define SYNC_ACTION_AMOUNT 20

//SD Card - on SPI1 on the Control Board V2, with a card detect line.
// SPI0 is the W5500 Ethernet controller, so the card must not go there.
#define SD_CS_PIN 29
#define SD_SCK_PIN 26
#define SD_MOSI_PIN 27
#define SD_MISO_PIN 28
#define SD_CARD_DETECT_PIN 30
#define SD_SPI_SPEED 18000000  // 18MHz
#define SD_BUFFER_SIZE 16384    // 16KB buffer
#define SD_MAX_FILES 1000
#define SD_MAX_FILE_NAME_LENGTH 100

//Files
#define GCODE_FILE_EXTENSION "gcode"
#define NC_FILE_EXTENSION "nc"
#define CNC_FILE_EXTENSION "cnc"
#define PLY_FILE_EXTENSION "ply"


#define SUPPORTED_GCODE_EXTENSIONS_AMOUNT 4
#define SUPPORTED_GCODE_EXTENSION_CHARS 10 //including the null char at the end of the string
const char SUPPORTED_GCODE_EXTENSIONS[SUPPORTED_GCODE_EXTENSIONS_AMOUNT][SUPPORTED_GCODE_EXTENSION_CHARS] = {

  GCODE_FILE_EXTENSION,  
  NC_FILE_EXTENSION,
  CNC_FILE_EXTENSION

};

#endif