# verify-vendor-management feature map

One file per onboarding sample in `data/samples/`. Each says how to reach the sample, how to drive it, and the end state it should reach.

## Stage 1: do we even need a vendor?

| Need sample | File | Decision | Why |
|---|---|---|---|
| figma | `data/samples/need/figma-buy.json` | buy | No existing tool, build or AI agent gives a shared design canvas |
| otter | `data/samples/need/otter-skip.json` | skip | The meeting tool already transcribes and Grok Bot writes the summary |

Drive: `make need SAMPLE=figma` and `make need SAMPLE=otter`. The first line ends `: buy` and `: skip`.

## Stage 2: onboard

| Sample | File | Route | Decision | Days open |
|---|---|---|---|---|
| zendesk | [zendesk.md](zendesk.md) | manager, security | approved_with_conditions | 1.1 |
| figma | [figma.md](figma.md) | manager | approved | 0.2 |
| asana | [asana.md](asana.md) | manager | approved | 0.9 |
| otter | [otter.md](otter.md) | manager, security | rejected | 1.0 |

## Stages 3 and 4: monitor and offboard

`make eval` drives the reviews (the Figma renewal carries `--need-check figma`) and the gated Zendesk exit. `python3 -m scripts.offboard_run lumen` replays the unused-vendor teardown; `harbor`, `pixel` and `north` are the other offboard samples.
