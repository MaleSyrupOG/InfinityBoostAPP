---
project: InfinityBoost Tools
type: wow_addon
language: lua
status: pre-implementation
date: '2026-03-04'
---

# Project Context: InfinityBoost Tools

## What Is This

A World of Warcraft addon (Lua) for the InfinityBoost boosting community. Provides advertising macro management, group inviting, buyer whispers, mass gold mailing, and transaction logging. Targets WoW: Midnight (12.0.x).

## Relationship to Main Project

This addon is a companion tool for the InfinityBoost web platform (`../frontend`, `../backend`, `../bot`). While the web platform handles customer-facing ordering, booster management, and Discord coordination, this addon provides in-game operational tools for advertisers and boosters.

## Technical Stack

- **Language**: Lua (WoW addon API)
- **Framework**: Ace3 (AceAddon, AceEvent, AceHook, AceConsole, AceTimer, AceDB, AceConfig, AceSerializer)
- **UI Library**: StdUi
- **Serialization**: LibSerialize + LibDeflate
- **Persistence**: WoW SavedVariables (InfinityBoostToolsDB, IBMacrosDB)
- **Minimap**: LibDBIcon-1.0 + LibDataBroker-1.1

## Reference Implementation

The addon design is based on analysis of OblivionAdTools v6.0.0 (by Honorax, for the Oblivion Marketplace community). The reference source code is obfuscated but was fully analyzed and documented. Key improvements over the reference: clean code, UUID-based macro IDs, multi-channel support, macro rotation, live preview, usage statistics, and InfinityBoost branding.

## Key Directories

```
addon/
├── _bmad-output/planning-artifacts/    -- BMAD planning docs (this project)
├── OblivionAdTools_extracted/          -- Reference addon source (obfuscated)
├── InfinityBoostTools PRD Epic.pdf     -- Original PRD/Epic document
├── OblivionAdTools Analysis InfinityBoost.pdf  -- Reference analysis
├── OblivionAdTools (4).zip             -- Reference addon zip
└── logo.png                            -- InfinityBoost logo (needs TGA conversion)
```

## Implementation Plan

8 epics, 34 stories, 5 phases. See `epics.md` for full breakdown.

## AI Rules

- Follow all rules from the parent `CLAUDE.md`
- All Lua code must be clean, readable, and maintainable — no obfuscation
- 100% Blizzard ToS compliance — all chat sends via SecureActionButton with human input
- Use Ace3 patterns consistently across all modules
- Keep module files independent — communicate via shared DB and core addon reference
