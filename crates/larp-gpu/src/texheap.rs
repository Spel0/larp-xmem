//! Host textures for the textures the title places, cut from heaps that
//! stay.
//!
//! A committed texture is an allocation of the graphics kernel's on
//! Microsoft's runtime, and the title places textures by the thousand a
//! second while it streams: a capture of a drive had 171,774 of them in
//! 150 s at 0.31 ms each on the title's render thread, 72% of the time of
//! its long frames. A texture placed in a heap that
//! is there already asks the kernel for nothing.
//!
//! The heaps and their pieces are D3D12 Memory Allocator's (`d3d12ma/`,
//! built by `build.rs`), behind the functions here: heaps sized by
//! [`choose_block_sizes`] in four lifetime-segregated pools of the layer's
//! (`d3d12ma/shim.cpp` has why the pools are the layer's and their heaps of
//! one size), and a piece taken back when the host destroys the texture
//! placed in it (the piece is the texture's private data).
//!
//! Whether a heap may be made for a texture is the budget's word
//! (`crate::cardmem::may_grow`): while the card's use with one more heap is
//! at or under the target, it may; from there a texture takes free space of
//! the heaps there are, which `crate::mips` holds free by dropping kept
//! textures. A texture that finds no room there has a heap made all the
//! same, counted: it is one the title shows. A texture larger than a heap
//! has a heap of its own, counted.
//!
//! No heap goes back to the driver when its last texture goes. A heap given
//! back that moment was followed, seconds to tens of seconds later, by a
//! read of the title's inside the range given back and a device removal; the
//! title on the console cuts its textures from ranges it owns, where a late
//! read of a texture gone finds old data and never faults. Once a frame the
//! empty heaps of all the pools are held under one ceiling in bytes, which
//! `crate::cardmem` sets by the card's room (`crate::cardmem::spare_bytes`),
//! and never released while younger than that long ([`MIN_EMPTY_AGE_MS`]);
//! those past both go back at once, the one empty the longest first
//! ([`keep_empty`]). Kept heaps are counted with the budget's line.
//!
//! A texture that takes 128 KiB or less at the default 64 KiB is placed
//! on 4 KiB instead where the host allows it and it then takes less
//! (`d3d12ma/shim.cpp` `on_4k`): the title streams tens of thousands of
//! textures smaller than 64 KiB, and at the default each takes that. They
//! have heaps of their own, so that their coming and going leaves the
//! larger textures' heaps whole spaces.
//! Counted with the budget's line (`crate::cardmem`).
//!
//! The layer lets a texture go only once the submissions that name
//! it have finished, so a piece is not taken again while the card may use
//! it. A piece holds what the texture before it held: the levels a
//! placement shows are uploaded before they are read
//! (`crate::texevents`).

use std::ffi::c_void;
use std::sync::OnceLock;
use std::sync::atomic::{AtomicU64, Ordering};

use windows::Win32::Graphics::Direct3D12::{
    D3D12_FEATURE_ARCHITECTURE, D3D12_FEATURE_DATA_ARCHITECTURE, D3D12_RESOURCE_DESC, D3D12_RESOURCE_STATES,
    ID3D12Resource,
};
use windows::Win32::Graphics::Dxgi::{CreateDXGIFactory2, DXGI_CREATE_FACTORY_FLAGS, IDXGIAdapter, IDXGIFactory4};
use windows::core::{HRESULT, Interface};

unsafe extern "C" {
    fn larp_d3d12ma_create(
        device: *mut c_void,
        adapter: *mut c_void,
        perm_block: u64,
        transient_block: u64,
        heaps: *mut *mut c_void,
    ) -> HRESULT;
    fn larp_d3d12ma_texture(
        heaps: *mut c_void,
        device: *mut c_void,
        desc: *const D3D12_RESOURCE_DESC,
        state: i32,
        grow: i32,
        transient: i32,
        texture: *mut *mut c_void,
        bytes: *mut u64,
        how: *mut u32,
        saved: *mut u64,
    ) -> HRESULT;
    fn larp_d3d12ma_bytes(heaps: *mut c_void, all: *mut u64, taken: *mut u64);
    fn larp_d3d12ma_blocks(heaps: *mut c_void, count: *mut u64, bytes: *mut u64, spare: *mut u64);
    fn larp_d3d12ma_empty_bytes(heaps: *mut c_void) -> u64;
    fn larp_d3d12ma_oldest_empty_ms(heaps: *mut c_void) -> u64;
    fn larp_d3d12ma_keep_empty(heaps: *mut c_void, max_bytes: u64, min_age_ms: u64);
}

/// Pool block sizes on VRAM-constrained discrete cards (<= 10 GiB) or when
/// `--card-budget <= 10 GiB` is explicitly requested: 32 MiB for permanent/RT
/// pools, 16 MiB for transient streamed mip and 4 KiB pools so empty blocks
/// return to the OS at finer granularity.
const SMALL_VRAM_PERM_BLOCK: u64 = 32 << 20;
const SMALL_VRAM_TRANSIENT_BLOCK: u64 = 16 << 20;
/// Pool block size on larger discrete cards (> 10 GiB) and UMA adapters:
/// preserves the original 64 MiB block size across all four pools (zero extra
/// dedicated heaps or heap-count growth) while retaining 4-pool lifetime
/// segregation.
const LARGE_VRAM_BLOCK: u64 = 64 << 20;
/// A pool heap's size on a card that takes the large tier: the unit the
/// empty-heaps ceiling's least (`crate::cardmem::SPARE_LEAST`) counts in.
pub(crate) const BLOCK: u64 = LARGE_VRAM_BLOCK;
/// How long, in ms, an empty heap is kept however far past the byte
/// ceiling the pools together are: a late read of a freed texture was
/// seen 35 s after its heap went back on RADV (and 5 s on the first
/// report of the family), so two minutes of grace keeps its range mapped
/// for the reads that come seconds to tens of seconds later.
const MIN_EMPTY_AGE_MS: u64 = 120_000;
/// Discrete cards at or below this dedicated VRAM / `--card-budget` threshold
/// use the smaller block sizes for finer heap reclamation.
const SMALL_VRAM_THRESHOLD: u64 = 10 << 30;

/// Whether D3D12 reports the host adapter as unified-memory architecture (UMA).
fn adapter_is_uma(host: &crate::host::Host) -> bool {
    let mut architecture = D3D12_FEATURE_DATA_ARCHITECTURE::default();
    // SAFETY: CheckFeatureSupport fills the correctly sized architecture
    // structure for node zero on this live device.
    unsafe {
        host.device.CheckFeatureSupport(
            D3D12_FEATURE_ARCHITECTURE,
            (&raw mut architecture).cast(),
            size_of_val(&architecture) as u32,
        )
    }
    .is_ok()
        && architecture.UMA.0 != 0
}

/// Selects `(perm_block, transient_block)` from the adapter's memory model,
/// dedicated VRAM, and optional `--card-budget` override.
///
/// On UMA adapters, `DXGI_ADAPTER_DESC::DedicatedVideoMemory` is often only a
/// small preallocated reservation (e.g. 128 MiB) rather than total usable GPU
/// memory (#3722). Avoid treating that reservation as total capacity: preserve
/// upstream's 64 MiB blocks on UMA unless `--card-budget` explicitly requests
/// a `<= 10 GiB` tier.
pub(crate) fn choose_block_sizes(dedicated_vram: Option<u64>, card_budget: Option<u64>, uma: bool) -> (u64, u64) {
    let effective = if uma {
        match card_budget {
            Some(b) => b,
            None => return (LARGE_VRAM_BLOCK, LARGE_VRAM_BLOCK),
        }
    } else {
        let dedicated = dedicated_vram.filter(|&v| v > 0);
        match (dedicated, card_budget) {
            (Some(v), Some(b)) => v.min(b),
            (Some(v), None) => v,
            (None, Some(b)) => b,
            (None, None) => return (LARGE_VRAM_BLOCK, LARGE_VRAM_BLOCK),
        }
    };
    if effective <= SMALL_VRAM_THRESHOLD {
        (SMALL_VRAM_PERM_BLOCK, SMALL_VRAM_TRANSIENT_BLOCK)
    } else {
        (LARGE_VRAM_BLOCK, LARGE_VRAM_BLOCK)
    }
}

/// The allocator and its pools (the shim's `Heaps`), kept for the run.
struct Allocator {
    ptr: *mut c_void,
    perm_block: u64,
    transient_block: u64,
}
// SAFETY: D3D12 Memory Allocator's allocator is made for use from any
// thread (its own locks).
unsafe impl Send for Allocator {}
// SAFETY: as above.
unsafe impl Sync for Allocator {}

static ALLOCATOR: OnceLock<Option<Allocator>> = OnceLock::new();

/// The most bytes of empty heaps a look found since the last line
/// ([`empty_bytes`], [`empty_since_line`]).
static EMPTY_MOST: AtomicU64 = AtomicU64::new(0);
/// The ceiling last said to [`keep_empty`].
static EMPTY_CEILING: AtomicU64 = AtomicU64::new(0);

/// The active transient pool block size chosen for the adapter.
pub(crate) fn base_block() -> u64 {
    ALLOCATOR.get().and_then(|a| a.as_ref()).map_or(LARGE_VRAM_BLOCK, |a| a.transient_block)
}

fn allocator(host: &crate::host::Host) -> Option<&'static Allocator> {
    ALLOCATOR
        .get_or_init(|| {
            let uma = adapter_is_uma(host);
            // SAFETY: plain queries and object creation; the allocator
            // holds the device and the adapter it is given.
            let made = unsafe {
                (|| -> windows::core::Result<(Allocator, Option<u64>)> {
                    let adapter: IDXGIAdapter = CreateDXGIFactory2::<IDXGIFactory4>(DXGI_CREATE_FACTORY_FLAGS(0))?
                        .EnumAdapterByLuid(host.device.GetAdapterLuid())?;
                    let dedicated = adapter.GetDesc().ok().map(|d| d.DedicatedVideoMemory as u64);
                    let (perm_block, transient_block) = choose_block_sizes(dedicated, crate::cardmem::asked(), uma);
                    let mut ptr = std::ptr::null_mut();
                    larp_d3d12ma_create(host.device.as_raw(), adapter.as_raw(), perm_block, transient_block, &mut ptr)
                        .ok()?;
                    Ok((Allocator { ptr, perm_block, transient_block }, dedicated))
                })()
            };
            match made {
                Ok((allocator, dedicated)) => {
                    tracing::info!(
                        uma,
                        dedicated_mb = dedicated.map_or(0, |v| v >> 20),
                        "placed textures: 4-pool tiered D3D12MA ({} MB permanent/RT, {} MB transient mip & 4 KiB), a \
                         heap made while the card's budget allows",
                        allocator.perm_block >> 20,
                        allocator.transient_block >> 20
                    );
                    Some(allocator)
                }
                Err(e) => {
                    tracing::error!(error = %e, "placed textures: no allocator for their host textures: none is made");
                    None
                }
            }
        })
        .as_ref()
}

/// A host texture of `desc` (the host's layout) in `state`, placed in a
/// piece of a heap of the allocator's (module comment: whether one may be
/// made for it). `transient`: true for streamed mip handles (placed in
/// separate transient heaps so leaving a scene lets blocks empty cleanly).
#[track_caller]
pub(crate) fn texture(
    host: &crate::host::Host,
    desc: *const D3D12_RESOURCE_DESC,
    state: D3D12_RESOURCE_STATES,
    transient: bool,
) -> Option<ID3D12Resource> {
    let allocator = allocator(host)?;
    let mut texture = std::ptr::null_mut();
    let (mut bytes, mut how, mut saved) = (0u64, 0u32, 0u64);
    let grow = crate::cardmem::may_grow(if transient { allocator.transient_block } else { allocator.perm_block });
    // SAFETY: the allocator and the device are live; `desc` is a whole
    // description the caller holds; the out pointers are ours.
    let made = unsafe {
        larp_d3d12ma_texture(
            allocator.ptr,
            host.device.as_raw(),
            desc,
            state.0,
            grow.into(),
            i32::from(transient),
            &mut texture,
            &mut bytes,
            &mut how,
            &mut saved,
        )
    };
    if made.is_err() || texture.is_null() {
        static SAID: std::sync::Once = std::sync::Once::new();
        SAID.call_once(|| {
            tracing::error!(
                error = %windows::core::Error::from(made),
                bytes,
                "placed textures: a host texture could not be placed in a heap: none is made (said once)"
            );
        });
        return None;
    }
    match how & 3 {
        1 => crate::cardmem::add(crate::cardmem::PAST_TARGET, 1),
        2 => crate::cardmem::add(crate::cardmem::OWN_HEAP, 1),
        _ => {}
    }
    crate::cardmem::add(crate::cardmem::PLACED, 1);
    if how & 4 != 0 {
        crate::cardmem::add(crate::cardmem::PLACED_SMALL, 1);
        crate::cardmem::add(crate::cardmem::PLACED_SMALL_SAVED, saved);
    }
    crate::made::at("texture placed in a heap", bytes);
    // SAFETY: a reference the call gave us.
    Some(unsafe { ID3D12Resource::from_raw(texture) })
}

/// The bytes of the heaps on the card and, of them, those in pieces taken
/// (the allocator's own counts); `None` before the first texture. A piece
/// given back is free space of its heap, for the next texture: the heap
/// itself goes back to the system only when it is empty, so letting
/// textures go lowers the second figure and, as a rule, not the card's
/// memory in use.
pub(crate) fn bytes() -> Option<[u64; 2]> {
    let allocator = ALLOCATOR.get()?.as_ref()?;
    let (mut heaps, mut taken) = (0u64, 0u64);
    // SAFETY: the allocator is live for the run; the out pointers are ours.
    unsafe { larp_d3d12ma_bytes(allocator.ptr, &mut heaps, &mut taken) };
    Some([heaps, taken])
}

/// The pools' heaps, their count and bytes, the bytes of all the
/// allocator's heaps (the rest are heaps of one texture), and how many of
/// the pools' heaps are empty and kept; `None` before the first texture. A
/// pass over the heaps: for a line, not a frame.
pub(crate) fn blocks() -> Option<[u64; 4]> {
    let allocator = ALLOCATOR.get()?.as_ref()?;
    let (mut count, mut pooled, mut spare, mut all, mut taken) = (0u64, 0u64, 0u64, 0u64, 0u64);
    // SAFETY: the allocator is live for the run; the out pointers are ours.
    unsafe {
        larp_d3d12ma_blocks(allocator.ptr, &mut count, &mut pooled, &mut spare);
        larp_d3d12ma_bytes(allocator.ptr, &mut all, &mut taken);
    }
    Some([count, pooled, all, spare])
}

/// The bytes of the pools' empty heaps together, 0 before the first
/// texture. A count the pools keep as heaps empty and fill, not a pass over
/// the heaps: said once a frame.
pub(crate) fn empty_bytes() -> u64 {
    let Some(allocator) = ALLOCATOR.get().and_then(Option::as_ref) else {
        return 0;
    };
    // SAFETY: the allocator is live for the run.
    let empty = unsafe { larp_d3d12ma_empty_bytes(allocator.ptr) };
    EMPTY_MOST.fetch_max(empty, Ordering::Relaxed);
    empty
}

/// Gives the pools' empty heaps back to the driver until they hold `most`
/// bytes or fewer together, the heap empty the longest first, whichever
/// pool holds it, and never a heap younger than [`MIN_EMPTY_AGE_MS`]. The
/// ceiling is `crate::cardmem::spare_bytes`'s, said once a frame. The late
/// reads that removed the device came 5.0 s and 35 s after the texture
/// went, so the heaps kept are the ones emptied last.
pub(crate) fn keep_empty(most: u64) {
    EMPTY_CEILING.store(most, Ordering::Relaxed);
    let Some(allocator) = ALLOCATOR.get().and_then(Option::as_ref) else {
        return;
    };
    // SAFETY: the allocator is live for the run.
    unsafe { larp_d3d12ma_keep_empty(allocator.ptr, most, MIN_EMPTY_AGE_MS) };
}

/// For the budget's line: the most bytes of empty heaps a look found since
/// the last line, the ceiling said last, and how long the heap empty the
/// longest has been empty, in ms; `None` before the first texture. A pass
/// over the heaps: for a line, not a frame.
pub(crate) fn empty_since_line() -> Option<[u64; 3]> {
    let allocator = ALLOCATOR.get()?.as_ref()?;
    // SAFETY: the allocator is live for the run.
    let oldest = unsafe { larp_d3d12ma_oldest_empty_ms(allocator.ptr) };
    Some([EMPTY_MOST.swap(0, Ordering::Relaxed), EMPTY_CEILING.load(Ordering::Relaxed), oldest])
}

#[cfg(test)]
mod block_size_tests {
    use super::{LARGE_VRAM_BLOCK, SMALL_VRAM_PERM_BLOCK, SMALL_VRAM_TRANSIENT_BLOCK, choose_block_sizes};

    #[test]
    fn discrete_selects_smaller_blocks_at_or_below_10g_and_preserves_64m_above_10g() {
        let small = (SMALL_VRAM_PERM_BLOCK, SMALL_VRAM_TRANSIENT_BLOCK);
        let large = (LARGE_VRAM_BLOCK, LARGE_VRAM_BLOCK);
        assert_eq!(choose_block_sizes(Some(8 << 30), None, false), small);
        assert_eq!(choose_block_sizes(Some(10 << 30), None, false), small);
        assert_eq!(choose_block_sizes(Some(12 << 30), None, false), large);
        assert_eq!(choose_block_sizes(Some(24 << 30), None, false), large);
        // `--card-budget` simulating an 8 GiB card on a 24 GiB discrete GPU uses the smaller blocks.
        assert_eq!(choose_block_sizes(Some(24 << 30), Some(8 << 30), false), small);
        // `--card-budget` higher than dedicated VRAM does not raise an 8 GiB discrete card out of the small tier.
        assert_eq!(choose_block_sizes(Some(8 << 30), Some(12 << 30), false), small);
    }

    #[test]
    fn uma_ignores_small_dedicated_reservation_and_preserves_64m_without_override() {
        let small = (SMALL_VRAM_PERM_BLOCK, SMALL_VRAM_TRANSIENT_BLOCK);
        let large = (LARGE_VRAM_BLOCK, LARGE_VRAM_BLOCK);
        // A UMA adapter reporting a small preallocated reservation (e.g. 128 MiB or 512 MiB)
        // must not be forced into the <= 10 GiB discrete block tier (#3722).
        assert_eq!(choose_block_sizes(Some(128 << 20), None, true), large);
        assert_eq!(choose_block_sizes(Some(512 << 20), None, true), large);
        assert_eq!(choose_block_sizes(Some(0), None, true), large);
        assert_eq!(choose_block_sizes(None, None, true), large);
        // Explicit `--card-budget` override still selects the matching tier on UMA.
        assert_eq!(choose_block_sizes(Some(128 << 20), Some(8 << 30), true), small);
        assert_eq!(choose_block_sizes(Some(128 << 20), Some(16 << 30), true), large);
    }

    #[test]
    fn unknown_discrete_adapter_preserves_64m_default_unless_card_budget_set() {
        let small = (SMALL_VRAM_PERM_BLOCK, SMALL_VRAM_TRANSIENT_BLOCK);
        let large = (LARGE_VRAM_BLOCK, LARGE_VRAM_BLOCK);
        assert_eq!(choose_block_sizes(None, None, false), large);
        assert_eq!(choose_block_sizes(Some(0), None, false), large);
        assert_eq!(choose_block_sizes(None, Some(8 << 30), false), small);
        assert_eq!(choose_block_sizes(None, Some(12 << 30), false), large);
    }
}

#[cfg(test)]
mod empty_heaps_tests {
    use std::time::Duration;

    use super::*;
    use windows::Win32::Graphics::Direct3D::D3D_FEATURE_LEVEL_12_0;
    use windows::Win32::Graphics::Direct3D12::{
        D3D12_RESOURCE_DIMENSION_TEXTURE2D, D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET, D3D12_RESOURCE_FLAG_NONE,
        D3D12_RESOURCE_FLAGS, D3D12_RESOURCE_STATE_COMMON, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12CreateDevice,
        ID3D12Device,
    };
    use windows::Win32::Graphics::Dxgi::Common::{DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_SAMPLE_DESC};

    const TEST_BLOCK: u64 = 8 << 20;

    /// A 1024 by 1024 RGBA texture with `flags`: 4 MB placed, two to a heap
    /// of [`TEST_BLOCK`]. A target goes to the targets' pool, apart from the
    /// others.
    fn texture_of_four_megabytes(flags: D3D12_RESOURCE_FLAGS) -> D3D12_RESOURCE_DESC {
        D3D12_RESOURCE_DESC {
            Dimension: D3D12_RESOURCE_DIMENSION_TEXTURE2D,
            Alignment: 0,
            Width: 1024,
            Height: 1024,
            DepthOrArraySize: 1,
            MipLevels: 1,
            Format: DXGI_FORMAT_R8G8B8A8_UNORM,
            SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
            Layout: D3D12_TEXTURE_LAYOUT_UNKNOWN,
            Flags: flags,
        }
    }

    /// A texture of `desc` placed in a heap of the allocator's, which may
    /// make one.
    ///
    /// # Safety
    /// `allocator` is the shim's live `Heaps` over `device`.
    unsafe fn place_texture(
        allocator: *mut c_void,
        device: &ID3D12Device,
        desc: &D3D12_RESOURCE_DESC,
    ) -> ID3D12Resource {
        let mut texture = std::ptr::null_mut();
        let (mut bytes, mut how, mut saved) = (0u64, 0u32, 0u64);
        // SAFETY: the caller's word; the out pointers are ours.
        unsafe {
            larp_d3d12ma_texture(
                allocator,
                device.as_raw(),
                desc,
                D3D12_RESOURCE_STATE_COMMON.0,
                1,
                0,
                &mut texture,
                &mut bytes,
                &mut how,
                &mut saved,
            )
            .ok()
            .unwrap();
            assert_eq!(bytes, 4 << 20);
            ID3D12Resource::from_raw(texture)
        }
    }

    /// The pools' heaps and, of them, the empty ones.
    fn heaps_and_empty(allocator: *mut c_void) -> [u64; 2] {
        let (mut count, mut bytes, mut spare) = (0u64, 0u64, 0u64);
        // SAFETY: the allocator is live; the out pointers are ours.
        unsafe { larp_d3d12ma_blocks(allocator, &mut count, &mut bytes, &mut spare) };
        [count, spare]
    }

    /// How long the heap empty the longest has been empty, in ms.
    fn oldest_empty_ms(allocator: *mut c_void) -> u64 {
        // SAFETY: the allocator is live.
        unsafe { larp_d3d12ma_oldest_empty_ms(allocator) }
    }

    /// Gives back empty heaps down to `most` bytes of them, of any age.
    fn keep_empty_in(allocator: *mut c_void, most: u64) {
        // SAFETY: the allocator is live.
        unsafe { larp_d3d12ma_keep_empty(allocator, most, 0) };
    }

    /// A device on the default adapter and the allocator over it, with
    /// heaps of [`TEST_BLOCK`].
    fn device_and_allocator() -> (ID3D12Device, *mut c_void) {
        // SAFETY: plain creation on the default adapter, and the allocator
        // over that device and its adapter; the out pointers are ours and
        // outlive the calls.
        unsafe {
            let mut device: Option<ID3D12Device> = None;
            D3D12CreateDevice(None, D3D_FEATURE_LEVEL_12_0, &mut device).unwrap();
            let device = device.unwrap();
            let adapter: IDXGIAdapter =
                CreateDXGIFactory2::<IDXGIFactory4>(DXGI_CREATE_FACTORY_FLAGS(0))
                    .unwrap()
                    .EnumAdapterByLuid(device.GetAdapterLuid())
                    .unwrap();
            let mut allocator = std::ptr::null_mut();
            larp_d3d12ma_create(device.as_raw(), adapter.as_raw(), TEST_BLOCK, TEST_BLOCK, &mut allocator)
                .ok()
                .unwrap();
            (device, allocator)
        }
    }

    /// The allocator on a real device: no heap goes back as it empties, and
    /// a ceiling gives back the heaps empty the longest first, down to it.
    #[test]
    #[ignore = "requires a hardware D3D12 adapter"]
    fn the_heaps_empty_the_longest_go_first_down_to_the_ceiling() {
        let (device, allocator) = device_and_allocator();
        let desc = texture_of_four_megabytes(D3D12_RESOURCE_FLAG_NONE);
        let mut textures: Vec<ID3D12Resource> = (0..6)
            // SAFETY: the allocator is live over `device`.
            .map(|_| unsafe { place_texture(allocator, &device, &desc) })
            .collect();
        assert_eq!(heaps_and_empty(allocator), [3, 0], "six textures of 4 MB in heaps of 8 MB");

        for _ in 0..3 {
            drop(textures.drain(..2));
            std::thread::sleep(Duration::from_millis(300));
        }
        assert_eq!(heaps_and_empty(allocator), [3, 3], "no heap is given back as it empties");
        // SAFETY: the allocator is live.
        assert_eq!(unsafe { larp_d3d12ma_empty_bytes(allocator) }, 3 * TEST_BLOCK);

        let first = oldest_empty_ms(allocator);
        keep_empty_in(allocator, 3 * TEST_BLOCK);
        assert_eq!(heaps_and_empty(allocator), [3, 3], "at the ceiling, none goes");

        keep_empty_in(allocator, 2 * TEST_BLOCK + TEST_BLOCK / 2);
        let second = oldest_empty_ms(allocator);
        assert_eq!(heaps_and_empty(allocator), [2, 2], "one heap past the ceiling goes");
        assert!(
            second + 200 <= first,
            "the heap emptied first went: the oldest was empty for {first} ms and is now {second} ms"
        );

        keep_empty_in(allocator, TEST_BLOCK);
        let third = oldest_empty_ms(allocator);
        assert_eq!(heaps_and_empty(allocator), [1, 1]);
        assert!(third + 200 <= second, "the heap emptied second went: {second} ms then {third} ms");

        keep_empty_in(allocator, 0);
        assert_eq!(heaps_and_empty(allocator), [0, 0], "with no ceiling, all go");
        assert_eq!(oldest_empty_ms(allocator), 0);
    }

    /// The ceiling is over the pools together: a heap empty in one pool and
    /// one in another make two heaps against it, and the one empty the
    /// longest goes whichever pool holds it.
    #[test]
    #[ignore = "requires a hardware D3D12 adapter"]
    fn the_ceiling_holds_the_empty_heaps_of_all_the_pools_together() {
        let (device, allocator) = device_and_allocator();
        let target = texture_of_four_megabytes(D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET);
        let plain = texture_of_four_megabytes(D3D12_RESOURCE_FLAG_NONE);
        // SAFETY: the allocator is live over `device`.
        let (in_targets, in_plain) =
            unsafe { (place_texture(allocator, &device, &target), place_texture(allocator, &device, &plain)) };
        assert_eq!(heaps_and_empty(allocator), [2, 0], "a heap in each pool");

        drop(in_targets);
        std::thread::sleep(Duration::from_millis(300));
        drop(in_plain);
        assert_eq!(heaps_and_empty(allocator), [2, 2]);

        keep_empty_in(allocator, TEST_BLOCK);
        assert_eq!(
            heaps_and_empty(allocator),
            [1, 1],
            "one empty heap for the pools together, not one for each"
        );
        assert!(oldest_empty_ms(allocator) < 200, "the heap kept is the one emptied last");

        // SAFETY: as above.
        let again = unsafe { place_texture(allocator, &device, &target) };
        assert_eq!(
            heaps_and_empty(allocator),
            [2, 1],
            "a target makes a heap again: the targets' pool kept none"
        );
        drop(again);
    }
}
