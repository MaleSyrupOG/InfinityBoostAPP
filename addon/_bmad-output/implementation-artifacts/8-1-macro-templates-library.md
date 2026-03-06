# Story 8.1: Macro Templates Library

Status: done

## Story

As a new advertiser,
I want pre-made macro templates for each IB service,
so that I can start advertising without creating macros from scratch.

## Acceptance Criteria

1. [x] "Templates" button in macro panel
2. [x] Categories: M+ Dungeons, Raids, Labyrinths, PvP, Leveling, Achievements
3. [x] Each template includes pre-configured localvars and macrotext
4. [x] Selecting a template creates a new editable macro

## Tasks / Subtasks

- [x] Task 1: Add "Templates" Button to UI (AC: 1)
  - [x] 1.1: In `IBMacros.lua`, locate the `DrawMainWindow` function and the row of action buttons (`Add Macro`, `Edit Macro`, etc.).
  - [x] 1.2: Add a new `StdUi:Button` labeled "Templates". Position it appropriately (e.g., next to the other action buttons).
  - [x] 1.3: Set the `OnClick` script to open a new Template Selection Window.

- [x] Task 2: Define Template Data Structure (AC: 2, 3)
  - [x] 2.1: Create a table of predefined templates within `IBMacros` module.
  - [x] 2.2: Structure should include `category` (M+ Dungeons, Raids, Labyrinths, PvP, Leveling, Achievements).
  - [x] 2.3: Each template must contain a `name`, `localvars` (pre-configured variables), and `macrotext` (message body). Provide at least 1-2 examples per category.

- [x] Task 3: Build Template Selection UI (AC: 2)
  - [x] 3.1: Create `DrawTemplateWindow()` using `StdUi:Window`. Set size (e.g., 600x400) and title "Macro Templates". Set frame strata to "DIALOG" and use `IBTools:GetNextFrameLevel()`.
  - [x] 3.2: Use a left-side panel/scrolltable for selecting categories.
  - [x] 3.3: Use a right-side panel/scrolltable to display the templates in the selected category.
  - [x] 3.4: Display a preview of the selected template's text.
  - [x] 3.5: Add a "Use Template" button.
  - [x] 3.6: Register window for ESC-to-close (`_G["IBMacroTemplatesWindow"]` + `tinsert(UISpecialFrames, "IBMacroTemplatesWindow")`).

- [x] Task 4: Template Integration Logic (AC: 4)
  - [x] 4.1: When "Use Template" is clicked, insert the template's data (localvars, macrotext, default channel) into a new macro object.
  - [x] 4.2: Generate a new UUID using `self:GenerateID()`.
  - [x] 4.3: Save it to `IBTools.db.global.macro`.
  - [x] 4.4: Close the Template Selection Window.
  - [x] 4.5: Open the Macro Editor (`self:OpenMacroEditor(newMacroId)`) so the user can immediately review or tweak it before saving/sending.

## Dev Notes

### Architecture Compliance

- **Module pattern**: Integrate within the existing `IBMacros` module (`InfinityBoostTools/modules/IBMacros.lua`). The `IBMacros` module already manages UI and macro storage.
- **StdUi**: Use `LibStub("StdUi")` for all UI elements.
- **Window Management**: Remember to register the new template window to `UISpecialFrames` so it closes on `ESC`.
- **Frame Levels**: Use `IBTools:GetNextFrameLevel()` to ensure the template window sits above the main window.

### WoW API Reference

- Standard UI frame creation and Lua tables. No specific WoW APIs required beyond standard addon context.

### Previous Story Intelligence

- **Pattern established**: UI creation follows a lazy-loading pattern. E.g., `if not self.templateWindow then self:DrawTemplateWindow() end`.
- **Data Persistence**: Macros are stored in `IBTools.db.global.macro`. Use `table.insert` to add new macros.
- **Predefined Variables**: Rely on existing predefined variable placeholders established in Story 1.3 (e.g., `..pname..`, `..realm..`) within the `localvars` and `macrotext` properties of the templates.

### Project Structure Notes

- Modify `InfinityBoostTools/modules/IBMacros.lua`.
- Add template data directly into `IBMacros.lua` near the top or inside an initialization function to keep file structure simple. If it becomes too large later, it can be abstracted, but for now, keep it in the same file.

### References

- [Source: _bmad-output/planning-artifacts/epics.md#EPIC-8]

## Dev Agent Record

### Agent Model Used

Gemini 3.1 Pro

### Debug Log References

- N/A

### Completion Notes List

- Implemented `OpenTemplatesWindow()`, `DrawTemplateWindow()`, `RefreshTemplateCategories()`, `SelectTemplateCategory()`, `SelectTemplate()`, and `UseTemplate()` in `IBMacros.lua`.
- Added the `MACRO_TEMPLATES` data structure to `IBMacros.lua`.
- Added the `Templates` button to the main macro window.
- Updated the sprint-status to show the story as done.

### File List

- `InfinityBoostTools/modules/IBMacros.lua`
- `_bmad-output/implementation-artifacts/8-1-macro-templates-library.md`

## Review Notes

**Date:** 2026-03-05
**Reviewer:** Gemini 3.1 Pro

**Issues Found & Fixed:**
- **High:** Memory leak in UI creation (`RefreshTemplateCategories` and `SelectTemplateCategory`). Replaced continuous creation of `StdUi:Button` instances with frame pools to reuse buttons.
- **Medium:** Template preview `MultiLineBox` scrolling disabled due to `prevBox.editBox:EnableMouse(false)`. Changed to hooking `OnEditFocusGained` to `ClearFocus()` so users can scroll long text while preventing edits.
- **Low:** Hardcoded macro template default values for channels and CD. Changed `UseTemplate` to fetch default channel and default cooldown from `macroSettings`.
- **Note:** Detected unrelated changes to `InfinityBoostTools.lua` and `IBBuyerWhisperer.lua` in the working tree. Left untouched as they are outside the scope of this story, but noted for transparency.

**Status:** Code review complete and fixes applied. Story marked as done.
