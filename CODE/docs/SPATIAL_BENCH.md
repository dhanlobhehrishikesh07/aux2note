# Aux2Note Spatial Audio v3 — 100-Track Real-Time Benchmark

- **Tracks:** 100 active 3D sources
- **Sample rate:** 48000 Hz
- **Auto Level-of-Detail (at 100 tracks):** `effective_er_order = 0` (shared FDN bus), `effective_width_copies = 1`
- **Platform:** Linux 4.19.0-gvisor / Python 3.10.16 / NumPy 1.26.3
- **Real-Time Target:** `< 50%` of audio block period (`0.67 ms` @ 64, `1.33 ms` @ 128, `2.67 ms` @ 256)

| Block | Budget (ms) | Stage | p10 (ms) | Median (ms) | p90 (ms) | % Budget (Med) |
| ---: | ---: | :--- | ---: | ---: | ---: | ---: |
| 64 | 1.33 | VBAP 7.1.4 (G @ X) | 0.176 | 0.186 | 0.231 | 14.0% |
| 64 | 1.33 | Ambisonics O1 7.1.4 | 0.185 | 0.204 | 0.248 | 15.3% |
| 64 | 1.33 | HOA3 16-ch Encode+Rot+Dec | 0.323 | 0.344 | 0.382 | 25.8% |
| 64 | 1.33 | Lagrange-3 Doppler Bank | 0.181 | 0.204 | 0.265 | 15.3% |
| 64 | 1.33 | Partitioned-FFT Binaural | 0.238 | 0.244 | 0.276 | 18.3% |
| 64 | 1.33 | Stereo Bus 2x2 XTC FIR | 0.104 | 0.111 | 0.163 | 8.3% |
| 64 | 1.33 | Householder FDN (LOD er=0, w=1) | 0.034 | 0.038 | 0.055 | 2.9% |
| 128 | 2.67 | VBAP 7.1.4 (G @ X) | 0.180 | 0.185 | 0.212 | 6.9% |
| 128 | 2.67 | Ambisonics O1 7.1.4 | 0.196 | 0.203 | 0.229 | 7.6% |
| 128 | 2.67 | HOA3 16-ch Encode+Rot+Dec | 0.333 | 0.350 | 0.372 | 13.1% |
| 128 | 2.67 | Lagrange-3 Doppler Bank | 0.281 | 0.302 | 0.588 | 11.3% |
| 128 | 2.67 | Partitioned-FFT Binaural | 0.290 | 0.296 | 0.331 | 11.1% |
| 128 | 2.67 | Stereo Bus 2x2 XTC FIR | 0.106 | 0.135 | 0.189 | 5.1% |
| 128 | 2.67 | Householder FDN (LOD er=0, w=1) | 0.040 | 0.053 | 0.073 | 2.0% |
| 256 | 5.33 | VBAP 7.1.4 (G @ X) | 0.355 | 0.501 | 0.631 | 9.4% |
| 256 | 5.33 | Ambisonics O1 7.1.4 | 0.385 | 0.526 | 0.722 | 9.9% |
| 256 | 5.33 | HOA3 16-ch Encode+Rot+Dec | 0.597 | 0.837 | 1.420 | 15.7% |
| 256 | 5.33 | Lagrange-3 Doppler Bank | 0.514 | 0.551 | 0.801 | 10.3% |
| 256 | 5.33 | Partitioned-FFT Binaural | 0.473 | 0.503 | 0.530 | 9.4% |
| 256 | 5.33 | Stereo Bus 2x2 XTC FIR | 0.116 | 0.119 | 0.148 | 2.2% |
| 256 | 5.33 | Householder FDN (LOD er=0, w=1) | 0.041 | 0.043 | 0.050 | 0.8% |

> Notes: All steady-state rendering paths use vectorized BLAS (`G @ X`), frequency-domain summation (only 2 IFFTs for 100 binaural tracks), pre-allocated in-place circular rings, and automatic LOD scaling for image-source order and decorrelated width so real-time audio stays well below 50% of block time.
