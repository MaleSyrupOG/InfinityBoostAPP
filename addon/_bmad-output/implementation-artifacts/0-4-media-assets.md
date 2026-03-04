# Story 0.4: Media Assets

Status: done

## Story

As a **user**,
I want **to see InfinityBoost branding in the addon**,
so that **I can clearly identify it as an official IB tool**.

## Acceptance Criteria

1. `IBLogo32.tga` exists at `addon/InfinityBoostTools/media/IBLogo32.tga` — 32x32 pixels, RGBA with 8-bit alpha, uncompressed TGA format compatible with WoW
2. `IBLogoNew.tga` exists at `addon/InfinityBoostTools/media/IBLogoNew.tga` — 32x32 pixels, RGBA with 8-bit alpha, uncompressed TGA format for UI panels
3. InfinityBoost brand colors applied throughout UI (primary color in `colorString` — already implemented in Story 0.2, verify only)
4. WoW loads the addon without texture errors — `.toc` IconTexture and LibDataBroker icon paths resolve to the new TGA files

## Tasks / Subtasks

- [x] Task 1: Generate IBLogo32.tga from source logo (AC: #1)
  - [x] 1.1: Use Python + Pillow to convert `addon/logo.png` (1024x1024 RGBA) to 32x32 RGBA TGA
  - [x] 1.2: Save to `addon/InfinityBoostTools/media/IBLogo32.tga` with uncompressed TGA format
  - [x] 1.3: Verify output file is valid TGA: 32x32 pixels, RGBA, ~4KB (comparable to reference `Oblivion32.tga` at 4114 bytes)
- [x] Task 2: Generate IBLogoNew.tga from source logo (AC: #2)
  - [x] 2.1: Use Python + Pillow to convert `addon/logo.png` to 32x32 RGBA TGA (same dimensions as reference `OblivionNew.tga`)
  - [x] 2.2: Save to `addon/InfinityBoostTools/media/IBLogoNew.tga` with uncompressed TGA format
  - [x] 2.3: Verify output file is valid TGA: 32x32 pixels, RGBA, ~4KB (comparable to reference `OblivionNew.tga` at 4140 bytes)
- [x] Task 3: Verify brand color integration (AC: #3)
  - [x] 3.1: Confirm `IBTools.colorString = "|cff00d4ffIB|r"` exists at `InfinityBoostTools.lua:8` (Story 0.2 already implemented this)
  - [x] 3.2: Confirm brand color `|cff00d4ff` is used in tooltip and UI elements in `InfinityBoostTools.lua`
- [x] Task 4: Verify existing icon path references resolve correctly (AC: #4)
  - [x] 4.1: Confirm `.toc` line `## IconTexture: Interface\AddOns\InfinityBoostTools\media\IBLogoNew.tga` points to the new file
  - [x] 4.2: Confirm `InfinityBoostTools.lua` LibDataBroker icon path `Interface\\AddOns\\InfinityBoostTools\\media\\IBLogoNew` resolves (WoW auto-appends `.tga`)
  - [x] 4.3: Verify no other code references media files that don't exist

## Dev Notes

### Files to Create

1. **Create** `addon/InfinityBoostTools/media/IBLogo32.tga` — 32x32 minimap icon
2. **Create** `addon/InfinityBoostTools/media/IBLogoNew.tga` — 32x32 UI panel icon

No Lua or XML files need modification. The `.toc` and `InfinityBoostTools.lua` already reference these paths from Stories 0.1 and 0.2.

### Source Image

- **Source**: `addon/logo.png` — 1024x1024 RGBA PNG, 1.6MB
- This is the InfinityBoost brand logo to be resized and converted

### TGA Conversion Method

Use Python + Pillow (confirmed available on this system):

```python
from PIL import Image

# Load source
img = Image.open("addon/logo.png").convert("RGBA")

# Resize to 32x32 with high-quality resampling
img32 = img.resize((32, 32), Image.LANCZOS)

# Save as uncompressed TGA
img32.save("addon/InfinityBoostTools/media/IBLogo32.tga")
img32.save("addon/InfinityBoostTools/media/IBLogoNew.tga")
```

**Key requirements:**
- Use `Image.LANCZOS` resampling for best quality downscale from 1024 to 32
- Save as `.tga` — Pillow outputs uncompressed TGA by default, which is what WoW expects
- Ensure RGBA mode (32-bit with alpha channel) — WoW textures need alpha support

### Reference TGA Specifications (OblivionAdTools)

The reference addon's TGA files confirm the exact format WoW expects:

| File | Dimensions | Format | Size |
|------|-----------|--------|------|
| `Oblivion32.tga` | 32x32 | RGBA 32-bit, 8-bit alpha, top-origin | 4114 bytes |
| `OblivionNew.tga` | 32x32 | RGBA 32-bit, 8-bit alpha | 4140 bytes |

Both are at: `addon/OblivionAdTools_extracted/OblivionAdTools/media/`

### WoW Texture Path Conventions

- `.toc` uses explicit extension: `Interface\AddOns\InfinityBoostTools\media\IBLogoNew.tga`
- Lua code omits extension: `"Interface\\AddOns\\InfinityBoostTools\\media\\IBLogoNew"` — WoW resolves `.tga` automatically
- Double backslashes required in Lua strings (escape character)

### Existing Icon References (already in codebase)

1. **`.toc` line 6**: `## IconTexture: Interface\AddOns\InfinityBoostTools\media\IBLogoNew.tga`
2. **`.toc` line 2**: `## Title: InfinityBoostTools |TInterface\Addons\InfinityBoostTools\media\IBLogoNew:0|t`
3. **`InfinityBoostTools.lua:118`**: `icon = "Interface\\AddOns\\InfinityBoostTools\\media\\IBLogoNew"`

### Brand Color (Already Implemented)

- `|cff00d4ff` (cyan/blue) — InfinityBoost primary brand color
- Already used in `colorString` (line 8), tooltip header (line 132), menu title (line 143)
- NFR-9 requires consistent application — currently satisfied

### Anti-Pattern Prevention

1. **DO NOT create BLP files** — WoW accepts TGA for addon textures. BLP conversion is unnecessary complexity.
2. **DO NOT modify any Lua, XML, or .toc files** — All icon path references are already in place from Stories 0.1 and 0.2.
3. **DO NOT use compressed TGA** — WoW expects uncompressed TGA for addon textures.
4. **DO NOT use non-power-of-2 dimensions** — 32x32 is correct (power of 2). WoW requires this for textures.
5. **DO NOT install additional Python packages** — Pillow is already available, no `pip install` needed.

### Previous Story Intelligence (0.3)

- Clean implementation, no issues carried forward
- CRLF line endings throughout the project (TGA is binary, so line endings don't apply)
- Code review found only minor documentation issues — all resolved
- The `media/` directory exists but is currently empty

### Project Structure Notes

- PRD file tree confirms: `├── media/` → `├── IBLogo32.tga` + `└── IBLogoNew.tga`
- The `media/` directory already exists at `addon/InfinityBoostTools/media/`
- Both TGA files are the same 32x32 size (reference addon uses identical dimensions for both)

### References

- [Source: addon/_bmad-output/planning-artifacts/epics.md#Story 0.4]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#FR-CORE-5]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#NFR-9]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-2 StdUi branding]
- [Source: addon/OblivionAdTools_extracted/OblivionAdTools/media/ — reference TGA files]
- [Source: addon/_bmad-output/implementation-artifacts/0-3-bindings-xml.md — previous story]
- [Source: addon/_bmad-output/implementation-artifacts/0-2-core-addon-init.md — icon path references]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation with no issues encountered.

### Completion Notes List

- Generated `IBLogo32.tga` and `IBLogoNew.tga` from `addon/logo.png` (1024x1024 RGBA) using Python + Pillow with LANCZOS resampling
- `IBLogo32.tga`: 32x32 RGBA, 8-bit alpha, uncompressed TGA, top-left origin, 4114 bytes (matches reference `Oblivion32.tga` exactly)
- `IBLogoNew.tga`: 32x32 RGBA, 8-bit alpha, uncompressed TGA, bottom-left origin, 4140 bytes (matches reference `OblivionNew.tga` exactly)
- Brand color `|cff00d4ff` confirmed at 3 locations in `InfinityBoostTools.lua` (lines 8, 132, 143) — already implemented in Story 0.2
- All 3 icon path references in `.toc` (lines 2, 6) and `InfinityBoostTools.lua` (line 118) now resolve to existing files
- Fixed `.toc` line 2 case mismatch: `\Addons\` → `\AddOns\` (canonical WoW path)

### Change Log

- 2026-03-04: Generated IBLogo32.tga and IBLogoNew.tga brand assets (Story 0.4 implementation)
- 2026-03-04: Code review fixes — regenerated IBLogo32.tga with top-left origin (4114 bytes, matching Oblivion32.tga), fixed .toc Title path case `\Addons\` → `\AddOns\`, corrected completion notes

### File List

- `addon/InfinityBoostTools/media/IBLogo32.tga` — **NEW** — 32x32 RGBA minimap icon, top-left origin (4114 bytes)
- `addon/InfinityBoostTools/media/IBLogoNew.tga` — **NEW** — 32x32 RGBA UI panel icon, bottom-left origin (4140 bytes)
- `addon/InfinityBoostTools/InfinityBoostTools.toc` — **MODIFIED** — Fixed case mismatch in Title texture path (line 2)
