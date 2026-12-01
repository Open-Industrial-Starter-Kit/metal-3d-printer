; jobctl.nc - a job-control test target, not a pattern.
;
; A small block that runs for a long time: ~600 bytes of geometry reaching
; CPU-C almost instantly, then about 35 seconds of scanning. That leaves a
; long window in which CPU-B is NOT busy, so Pause, Resume and Stop can be
; pressed and watched.
;
; The pattern files are the opposite shape -- hundreds of KB in a single M611
; block. sendCPUCChunkAndWait() spins until each chunk is acked and the main
; loop does not run meanwhile, so CPU-B's whole JSON API is frozen for the
; duration of that transfer. That is why Pause and Stop look dead on a big
; file: the commands are not refused, they are not read.
;
; GALVO ONLY: no M610 and no M600, so the gantry gets nothing and nothing
; recoats. 100 mm/s so the mirrors can be followed by eye.
G21
G90
M611
F6000
G0 X60 Y60
M3 S800
G1 X190 Y60
G1 X190 Y190
G1 X60 Y190
G1 X60 Y60
M5
G0 X125 Y60
M3 S800
G1 X190 Y125
G1 X125 Y190
G1 X60 Y125
G1 X125 Y60
M5
G0 X60 Y60
M3 S800
G1 X190 Y60
G1 X190 Y190
G1 X60 Y190
G1 X60 Y60
M5
G0 X125 Y60
M3 S800
G1 X190 Y125
G1 X125 Y190
G1 X60 Y125
G1 X125 Y60
M5
G0 X60 Y60
M3 S800
G1 X190 Y60
G1 X190 Y190
G1 X60 Y190
G1 X60 Y60
M5
G0 X125 Y60
M3 S800
G1 X190 Y125
G1 X125 Y190
G1 X60 Y125
G1 X125 Y60
M5
G0 X60 Y60
M3 S800
G1 X190 Y60
G1 X190 Y190
G1 X60 Y190
G1 X60 Y60
M5
G0 X125 Y60
M3 S800
G1 X190 Y125
G1 X125 Y190
G1 X60 Y125
G1 X125 Y60
M5
