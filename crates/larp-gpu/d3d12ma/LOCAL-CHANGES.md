# Local changes to D3D12 Memory Allocator

`D3D12MemAlloc.h` and `D3D12MemAlloc.cpp` are AMD's D3D12 Memory Allocator 3.3.0 as released, with the changes below. Each one is marked `larp:` in the code. `shim.cpp` is ours and is not part of the release. To update the allocator, take the new release and apply these changes again.

## Empty blocks stay until the layer releases them

Upstream keeps at most one completely empty block per block vector and deletes the others in `BlockVector::Free`. It also deletes a block that empties while the process is over the system's budget, and deletes an empty last block when another block frees a piece.

Here `BlockVector::Free` never deletes a block. The title can read a freed texture seconds after it destroyed it, and when the heap had already been released the device was removed. The layer releases empty blocks itself, once a frame, through the pool functions below (`shim.cpp` `larp_d3d12ma_keep_empty`).

What changed in `BlockVector`:

- `m_HasEmptyBlock` became `m_EmptyBlockCount`, the number of empty blocks now. `CreateBlock` and `Free` raise it, and `CommitAllocationRequest` lowers it when an empty block takes a piece. `GetEmptyBlockCount` reads it without a pass over the blocks.
- `NormalBlock::m_EmptySinceMs` is the `GetTickCount64()` time at which the block last became empty. `CreateBlock` and `Free` set it.
- `FindOldestEmptyBlock` finds the block that has been empty the longest. `GetOldestEmptySince` reads its time under the read lock, and `ReleaseOldestEmptyBlock` deletes it under the write lock (the heap itself is released after the lock), never below the vector's minimum block count.

The same holds in the allocator's default pools, which the layer does not use: an empty block there is never released. Defragmentation is not used by the layer and was not changed.

## Pool functions

`Pool` has three public functions that call the block vector's: `GetEmptyBlockCount`, `GetOldestEmptySince` and `ReleaseOldestEmptyBlock`. They are declared in `D3D12MemAlloc.h` with a `larp:` note.

## This fork's shim (`shim.cpp`)

`larp_d3d12ma_keep_empty` also takes a minimum age: a heap empty for less than that long is never
released, however far past the byte ceiling the pools together are. The layer passes 120 s
(`crate::texheap`): the late reads behind this change came 5 s after the heap went back in the
first report and 35 s after, on RADV, in a later one. Empty bytes are counted per pool by that
pool's block size (`Heaps::block_sizes`), as this fork's pools are sized in tiers.
