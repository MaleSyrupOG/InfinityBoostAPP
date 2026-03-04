---
stepsCompleted: [1, 2, 3, 4, 5, 6]
status: complete
date: '2026-03-04'
author: InfinityBoost Team
---

# Product Brief: InfinityBoost Tools (WoW Addon)

## Executive Summary

InfinityBoost Tools (IBTools) is a World of Warcraft addon that provides boosters and advertisers of InfinityBoost with an integrated toolkit for managing advertising macros with dynamic variables, group invitations, buyer communication, gold distribution via mail, and transaction logging. The addon targets WoW: Midnight (12.0.x, Interface TOC 120001) and is based on a thorough analysis of OblivionAdTools v6.0.0 with significant improvements in code quality, features, and UX.

## Problem Statement

InfinityBoost advertisers and boosters currently lack a unified, branded in-game tool for managing their daily operations. The reference addon (OblivionAdTools) for the Oblivion community demonstrates the value of such a tool but suffers from obfuscated code, missing features (no multi-channel, no rotation, no live preview, no statistics), fragile data structures (array indices instead of UUIDs), and is branded for a competitor. InfinityBoost needs its own clean, maintainable, feature-rich addon.

## Target Users

| Persona | Role | Primary Need |
|---------|------|-------------|
| Advertiser | Posts boost services in Trade/Services chat channels | Efficient macro management with dynamic links, cooldown tracking, multi-channel sending |
| Booster/Collector | Executes boosts and distributes gold | Group invites, mail-based gold distribution, transaction logging |
| Team Lead | Manages a team of advertisers | Macro sync via BNet, standardized templates, usage statistics |
| Admin/Manager | Oversees operations | Audit trails (mail log, trade log), productivity metrics |

## Product Vision

A professional-grade, ToS-compliant WoW addon that makes InfinityBoost's in-game operations faster, more reliable, and fully auditable — while being clean code that the team can maintain and extend.

## Key Differentiators vs OblivionAdTools

| Aspect | Oblivion | InfinityBoost |
|--------|----------|--------------|
| Code | Obfuscated loadstring + char codes | Clean, readable, Git-versioned |
| Macro IDs | Array index (fragile) | UUID (robust) |
| Main macro | radioButton 0/1 | isMainMacro boolean |
| Char count | String type (incorrect) | Number type |
| Multi-channel | No | Yes (Trade + Services simultaneously) |
| Rotation | No | Sequential + random |
| Live preview | No (dry-run on save only) | Real-time with debounce |
| Statistics | No | Per-character usage counters |
| Tags | No | Tag-based organization |
| Enable/disable | Delete only | Toggle without deleting |
| Error handling | Minimal | pcall with descriptive messages |

## Technical Stack

| Component | Library | Purpose |
|-----------|---------|---------|
| Framework | Ace3 (AceAddon, AceEvent, AceHook, AceConsole, AceTimer, AceDB, AceConfig, AceSerializer) | Modules, events, timers, persistence |
| UI | StdUi | Windows, tables, editboxes, dropdowns, tooltips |
| Minimap | LibDBIcon-1.0 + LibDataBroker-1.1 | Minimap button |
| Serialization | LibSerialize + LibDeflate | Import/export/sync of macros |
| Persistence | SavedVariables (InfinityBoostToolsDB, IBMacrosDB) | Data persistence between sessions |

## Expansion Context

- **Expansion**: World of Warcraft: Midnight (11th expansion, Worldsoul Saga part 2)
- **Game version**: 12.0.x (launched March 2, 2026)
- **Interface TOC**: 120001
- **Max level**: 90
- **New boostable content**: Labyrinths (megadungeons), Prey system (open-world encounters), new raids/M+ pool
- **Advertising channel**: /4 (Services) remains primary

## Success Criteria

1. Addon loads without errors on WoW Midnight 12.0.x
2. All 7 core modules functional (Macros, Group Inviter, Buyer Whisperer, Mail Sender, Mail Log, Trade Log, Gold Panel)
3. 100% ToS compliant (all chat sends require human input via SecureActionButton)
4. Macro system handles dynamic variables, multi-channel, rotation, and live preview
5. BNet sync functional for team macro distribution
6. Import/export compatible for sharing via Discord/pastebin
7. All transaction logs auditable with search and filtering

## Scope

### In Scope (v1.0.0)
- EPIC-0: Core scaffolding (TOC, init, slash commands, minimap, DB)
- EPIC-1: Macro system (full feature set including rotation, multi-channel, preview, sync, import/export, stats)
- EPIC-2: Group Inviter (sequential invites with tracking)
- EPIC-3: Buyer Whisperer (mass whispers with templates)
- EPIC-4: Mail Sender (mass gold distribution)
- EPIC-5: Mail Log (searchable mail history)
- EPIC-6: Trade Log (automatic trade recording)
- EPIC-7: Gold Panel (current gold display)

### Out of Scope (v1.1+)
- EPIC-8: Macro Templates Library
- EPIC-8: Discord Bot integration (addon-to-bot bridge)
- EPIC-8: Advanced statistics dashboard with charts

## Implementation Phases

| Phase | Content | Estimate |
|-------|---------|----------|
| Phase 1 — MVP | EPIC-0 + EPIC-1 (stories 1.1-1.5, 1.9-1.10) | 2-3 weeks |
| Phase 2 — Macros complete | EPIC-1 (stories 1.6-1.8, 1.11-1.13) | 1-2 weeks |
| Phase 3 — Operations | EPIC-2 + EPIC-3 | 1-2 weeks |
| Phase 4 — Gold tracking | EPIC-4 + EPIC-5 + EPIC-6 + EPIC-7 | 2 weeks |
| Phase 5 — Polish | EPIC-8 features | Ongoing |

## Risks & Mitigations

| Risk | Mitigation |
|------|-----------|
| Blizzard ToS changes around addon chat sending | SecureActionButton pattern is longstanding; monitor patch notes |
| Channel indices (2=Trade, 4=Services) vary by realm | Use GetChannelName() with fallback detection |
| Rate limiting on public channels (post-8.2.5) | Enforce minimum 10s cooldown, visual countdown |
| Macro character limit (255) | Real-time char counter with color coding, block send if exceeded |
| BNet sync reliability | Staggered sending with C_Timer, password validation, cancel button |
