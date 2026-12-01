# Aux2Note Spatial Audio v3 — 100-Track Real-Time Benchmark

- **Tracks:** 100 active 3D sources
- **Sample rate:** 48000 Hz
- **Auto Level-of-Detail (at 100 tracks):** `effective_er_order = 0` (shared FDN bus), `effective_width_copies = 1`
- **Platform:** Linux 4.19.0-gvisor / Python 3.10.16 / NumPy 1.26.3
- **Real-Time Target:** `< 50%` of audio block period (`0.67 ms` @ 64, `1.33 ms` @ 128, `2.67 ms` @ 256)

| Block | Budget (ms) | Stage | p10 (ms) | Median (ms) | p90 (ms) | % Budget (Med) |
| ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| 64 | 1.33 | VBAP 7.1.4 (G @ X) | 0.363 | 0.374 | 0.389 | 28.0% |
| 64 | 1.33 | Ambisonics O1 7.1.4 | 0.161 | 0.166 | 0.184 | 12.4% |
| 64 | 1.33 | HOA3 16-ch Encode+Rot+Dec | 0.259 | 0.269 | 0.287 | 20.2% |
| 64 | 1.33 | Lagrange-3 Doppler Bank | 0.228 | 0.236 | 0.255 | 17.7% |
| 64 | 1.33 | Partitioned-FFT Binaural | 0.197 | 0.201 | 0.216 | 15.1% |
| 64 | 1.33 | Stereo Bus 2x2 XTC FIR | 0.090 | 0.090 | 0.108 | 6.8% |
| 64 | 1.33 | Householder FDN (LOD er=0, w=1) | 0.101 | 0.104 | 0.132 | 7.8% |
| 128 | 2.67 | VBAP 7.1.4 (G @ X) | 0.367 | 0.383 | 0.429 | 14.4% |
| 128 | 2.67 | Ambisonics O1 7.1.4 | 0.168 | 0.174 | 0.193 | 6.5% |
| 128 | 2.67 | HOA3 16-ch Encode+Rot+Dec | 0.273 | 0.283 | 0.302 | 10.6% |
| 128 | 2.67 | Lagrange-3 Doppler Bank | 0.336 | 0.347 | 0.439 | 13.0% |
| 128 | 2.67 | Partitioned-FFT Binaural | 0.225 | 0.230 | 0.246 | 8.6% |
| 128 | 2.67 | Stereo Bus 2x2 XTC FIR | 0.090 | 0.091 | 0.106 | 3.4% |
| 128 | 2.67 | Householder FDN (LOD er=0, w=1) | 0.105 | 0.110 | 0.131 | 4.1% |
| 256 | 5.33 | VBAP 7.1.4 (G @ X) | 0.513 | 0.583 | 0.643 | 10.9% |
| 256 | 5.33 | Ambisonics O1 7.1.4 | 0.286 | 0.347 | 0.441 | 6.5% |
| 256 | 5.33 | HOA3 16-ch Encode+Rot+Dec | 0.411 | 0.514 | 0.593 | 9.6% |
| 256 | 5.33 | Lagrange-3 Doppler Bank | 0.566 | 0.614 | 0.692 | 11.5% |
| 256 | 5.33 | Partitioned-FFT Binaural | 0.360 | 0.379 | 0.405 | 7.1% |
| 256 | 5.33 | Stereo Bus 2x2 XTC FIR | 0.103 | 0.104 | 0.124 | 2.0% |
| 256 | 5.33 | Householder FDN (LOD er=0, w=1) | 0.117 | 0.122 | 0.143 | 2.3% |

> Notes: All steady-state rendering paths use vectorized BLAS (`G @ X`), frequency-domain summation (only 2 IFFTs for 100 binaural tracks), pre-allocated in-place circular rings, and automatic LOD scaling for image-source order and decorrelated width so real-time audio stays well below 50% of block time.
