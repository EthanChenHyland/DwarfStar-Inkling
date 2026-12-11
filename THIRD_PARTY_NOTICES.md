# Third-party notices

DwarfStar Inkling's own code is MIT licensed (see `LICENSE`). It derives from a snapshot of DwarfStar Q4 v0.2.1, itself derived from DwarfStar 1.1.1 (MIT; see
[PROVENANCE.md](PROVENANCE.md)). None of the components below is vendored in this repository: each is
fetched by an explicit, hash-verified command from its original source into Inkling's own folders on the user's Mac. This
repository holds only their pins (names, revisions, sizes, hashes) in `config/`, `acp/omp-lock/` and
`release/manifest.json`. Licences below are as published by each project (checked 2026-12-10); the projects' own
licence texts govern.

## Software

| Component | Use in DwarfStar Inkling | Licence | In this repository |
|---|---|---|---|
| [Splash-m1](https://github.com/paperniuk/splash) `1.7.7-m1` @ `cfffd2a`, a community M1/M2 port of [Inco's Splash](https://github.com/incoai/splash) | Model runtime, stock packaged release, fetched by `bin/dsink runtime acquire` | Apache-2.0 (both repositories); the release tarball carries its own `LICENSE` and `THIRD_PARTY_NOTICES` | pins only |
| [Oh My Pi](https://www.npmjs.com/package/@oh-my-pi/pi-coding-agent) `@oh-my-pi/pi-coding-agent` 18.4.5 and the packages its lockfile names | ACP coding agent, installed from npm by `bin/dsink agent-runtime acquire`; Inkling applies one documented approval-scoping edit to its own copy (`acp/omp-patch.json`) | MIT (`pi-coding-agent`); each dependency under its own licence, as named in `acp/omp-lock/bun.lock` | lockfile and pins only |
| [Playwright](https://github.com/microsoft/playwright) 1.64.1 | Optional browser tool for the agent (`agent-tools`), installed by `npm ci` | Apache-2.0 | `package.json` and lockfile only |
| [Puppeteer](https://github.com/puppeteer/puppeteer) 25.14.0 | Optional browser tool for the agent (`agent-tools`), installed by `npm ci` | Apache-2.0 | `package.json` and lockfile only |
| KimiCU (optional, `/Applications/KimiCU.app`) | Local computer-use tools for the agent, if the user installed it | the vendor's terms | nothing |

## Model weights

No model weights are in this repository, in an Inkling backup or in a release. `bin/dsink model acquire` downloads them from
the publishers' own Hugging Face repositories at pinned revisions and verifies every file.

| Model | Pinned revision | Licence | Notes |
|---|---|---|---|
| [thinkingmachines/Inkling-2-Mini](https://huggingface.co/thinkingmachines/Inkling-2-Mini) | `fcd43a4241eb71e9f56f5f4d4bb125438cc613d9` | Apache-2.0 (model card); a separate Model Acceptable Use Policy is linked from the card | the official release; Inkling's target, downloaded only from Thinking Machines' repository, never redistributed |
| [incoai/Inkling-2-Mini-DFlash2](https://huggingface.co/incoai/Inkling-2-Mini-DFlash2) | `4f9088ea66c21f2b99ed657d1941c306b03e84d2` | Apache-2.0 (model card metadata; no LICENSE file in the repository) | DFlash2 draft required by Splash 1.7.7-m1; downloaded only from this repository, never redistributed |
