# larp-xmem (`rdna4-linux`)

Linux + AMD RDNA 2–4 performance fork of `larpcity/larp`, combining the latest `origin/main` engine optimizations with `release/linux-v1.2.3` Linux/RADV support and targeted CPU/GPU ports from `vice-xmem`

---

## Quick Start (Linux / AMD)

### 1. Install build tools
```bash
# Arch / CachyOS
sudo pacman -S clang lld llvm cargo-xwin directx-shader-compiler
```

### 2. Configure `~/.config/larp/linux.env`
```bash
mkdir -p ~/.config/larp
cat > ~/.config/larp/linux.env <<'EOF'
LARP_GAME_EXE="/path/to/game/game_scarlett_master.exe"
LARP_HOME="/path/to/larp-home"
# Optional: PROTONPATH="/path/to/proton"

LARP_LINUX_GPU="amd"
LARP_RESOLUTION="3440x1440"       # or "1080p", "1440p", "4k"
LARP_UPSCALER="fsr"
LARP_UPSCALER_SCALE="quality"
LARP_FRAME_GENERATION="2x"        # "off" or "2x"
LARP_FRAME_GENERATOR="fsr"
LARP_DISPLAY_MODE="borderless"

# Recommended Linux / RADV / single-CCD SMT CPU tuning
LARP_RADV_TRANSFER_QUEUE="1"
LARP_CORES="spread"
WINEDEBUG="-all"
VKD3D_DEBUG="none"
VKD3D_SHADER_DEBUG="none"
DXVK_LOG_LEVEL="none"
GLIBC_TUNABLES="glibc.pthread.rseq=0"
DISABLE_LSFGVK="1"
EOF
```

### 3. Build, setup once, and run
```bash
./linux/build.sh
./linux/setup.sh          # fetches FidelityFX FSR 4 + FG DLLs & initializes prefix
./linux/run.sh
```
- Press **`F9`** in-game for the performance overlay, **`F10`** for settings.

---

## Performance vs. Original `larp` (`v1.2.3-linux`)

Measured on **AMD RX 9060 XT (16 GB, RDNA 4) + Ryzen 7 5800X3D** at **3440×1440 Ultrawide**, FSR 4 Quality, RT ON (`play.log` real rendered frames before 2× FG):

| Metric | Stock `larp v1.2.3-linux` | `larp-xmem` (`rdna4-linux`) | Delta |
|---|---|---|---|
| **Real rendered FPS** | `14.7 – 19.4 fps` | **`21.1 – 30.5 fps`** (steady `23–25+`) | **+35% to +50% real FPS** |
| **Displayed FPS (2× FSR FG)** | `~30 – 38 fps` | **`~45 – 61 fps`** | Smooth ultrawide |
| **`preparing` CPU time** | `20.6 – 30.7 ms/frame` | **`4.5 – 9.9 ms/frame`** | **3.5× faster** |
| **p99 frame time** | `71.3 – 107.2 ms` | **`44.1 – 53.9 ms`** | **~2× smoother** |
| **Frame-to-frame p95 delta** | `23.7 – 53.0 ms` | **`3.4 – 8.4 ms`** | **5× less stutter** |
| **Process RAM** | `10.2 GB` | **`7.8 – 7.9 GB`** | **-2.3 GB RAM** |
| **VRAM** | `12.4 GB` | **`10.7 – 11.4 GB`** | **-1.0 to -1.7 GB VRAM** |

---

## Why It's Better

- **Living Linux + `main` merge base:** Combines `release/linux-v1.2.3` with all 78 newer `origin/main` commits (`mimalloc` global allocator, macro-tile cache-line coalesced texture detiling, present fast-path, warm pipeline manifest + cached root signatures, 34% faster Wave64 shader translation).
- **AVX2 + BMI2 BCPack/BC7 decoder (`larp-formats`):** Replaces scalar BCPack with a 16-lane AVX2 rANS + BMI2 fast BC7 decoder (2.5×–3.8× texture decompression throughput, bit-exact with scalar fallback).
- **DirectStorage contiguous read merging:** Coalesces adjacent disk reads (≤4 MiB / ≤64 KiB gap), cutting Wine disk read syscalls ~2× during city streaming.
- **RADV GPU & barrier improvements:** Flat `global_store`/`global_atomic` UAV barrier fence fix (`e60de8a`), redundant UAV/global barrier deduplication, RADV hardware SDMA transfer queue (`LARP_RADV_TRANSFER_QUEUE=1`), and opt-in true `D3D12_COMMAND_LIST_TYPE_COMPUTE` async compute (`LARP_ASYNC_COMPUTE=1`).
- **Single-CCD physical-core thread spread (`LARP_CORES=spread`):** Spreads title worker & recording threads across distinct physical cores instead of SMT siblings on single-CCD SMT CPUs (6–8 core desktop/handheld CPUs).

---

## Recommended Settings

| Variable | Recommended | Why |
|---|---|---|
| `LARP_RADV_TRANSFER_QUEUE` | `1` | Unlocks RADV's hardware SDMA copy queue for host→GPU uploads (~2× lower frame time on AMD). |
| `LARP_CORES` | `spread` | Avoids SMT sibling contention on single-CCD SMT CPUs (6–8 core desktop/handheld); use `ccd` on dual-CCD CPUs. |
| `LARP_UPSCALER` / `LARP_UPSCALER_SCALE` | `fsr` / `quality` | Native FSR 4 upscaling on RDNA 4. |
| `LARP_FRAME_GENERATION` / `LARP_FRAME_GENERATOR` | `2x` / `fsr` | Smooth 50–60+ displayed FPS at 3440×1440 (set `off` when benchmarking real FPS). |
| `LARP_ASYNC_COMPUTE` | `0` (opt-in `1`) | Real `COMPUTE` queue with RADV barrier sanitization; crash-free on RDNA 4, lowers VRAM ~0.6 GB. |
| `WINEDEBUG`, `VKD3D_DEBUG`, `DXVK_LOG_LEVEL` | `-all` / `none` | Eliminates Wine/vkd3d/DXVK logging overhead. |
| `GLIBC_TUNABLES` | `glibc.pthread.rseq=0` | Avoids glibc rseq overhead under Wine. |
| `RADV_PERFTEST=nosam` | **Do NOT set** | Disables ReBAR/SAM and hurts upload performance on split-memory `larp`. |
