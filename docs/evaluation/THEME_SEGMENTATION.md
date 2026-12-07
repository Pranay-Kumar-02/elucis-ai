# Theme segmentation (IMP-44): evaluated, not adopted

**Decision (owner, 2 Dec 2026):** keep `THEME_SEGMENTATION` off by default. Revisit after the
clustering is tuned (IMP-40, [TUNING_REPORT.md](TUNING_REPORT.md)); clustering tuning needs a
labelled CSV with theme/request group names.

## What was tried

With the switch on, the cluster step splits classified records by their CP-02 label into
concern, positive and other, clusters each segment separately, and gives CP-03 the theme's
label and sentiment mix with a rule that rejects a name contradicting the majority. The aim
was to stop mixed themes being named after a minority (a 91% praise theme named after three
cost complaints).

## Method

Two workspaces, each analysed with the switch off (the default) and on, same data, same
models (`qwen3:4b`, `qwen3-embedding:0.6b`), CP-03 1.0.0. "Majority" is the share of concern
(issue categories or negative sentiment) or positive (praise or positive sentiment) records;
"name matches majority" applies the IMP-44 naming rule to the stored name. The trial
TurboTax workspace imported 1,940 analysable records against 1,971 in the demo workspace
(same source file, a separate import).

## Summary

| Workspace | Themes | Pain points | Coverage | Request groups | Names match majority |
|---|---|---|---|---|---|
| TurboTax, off | 3 | 1 | 20% | 76 | 3 of 3 |
| TurboTax, on | 3 | 1 | 57% | 83 | 3 of 3 |
| Evaluation, off | 8 | 5 | 19% | 265 | 8 of 8 |
| Evaluation, on | 3 | 1 | 35% | 248 | 3 of 3 |

## Why it was not adopted

- **Specific themes collapse.** On the Evaluation set, eight specific themes (account hacked,
  login issues after an update, verification codes not received, suspensions without a
  reason, and others) merge into one 536-record theme, "Account security and data privacy
  concerns". Pain points fall from 5 to 1. A product manager loses exactly the detail the
  themes are for.
- **Duplicate names.** On TurboTax the segmented run produces two themes called "TurboTax
  Deluxe features removed" (611 records and 5 records).
- **Coverage is not the goal on its own.** Coverage rises (20% to 57%, 19% to 35%), but the
  added records sit almost entirely in the large broad themes (536 of 556 assigned Evaluation
  records are in the catch-all theme; 1,104 of 1,109 TurboTax records are in two themes).
- The naming problem it targeted did not occur in the default runs of these two workspaces
  (every name already matched its majority).

## Per-theme results

#### TurboTax, before (segmentation off)

1971 records · 3 themes · 1 pain points · coverage 20% · 76 request groups

| Theme | Records | Majority | Pain point | Name matches majority |
|---|---|---|---|---|
| Turbo Tax user satisfaction over years | 234 | positive 91% | no | yes |
| Easy to use | 117 | positive 97% | no | yes |
| TurboTax Deluxe features removed | 36 | concern 94% | yes | yes |

#### TurboTax, after (segmentation on)

1940 records · 3 themes · 1 pain points · coverage 57% · 83 request groups

| Theme | Records | Majority | Pain point | Name matches majority |
|---|---|---|---|---|
| TurboTax Deluxe features removed | 611 | concern 93% | yes | yes |
| Long-term TurboTax user satisfaction | 493 | positive 100% | no | yes |
| TurboTax Deluxe features removed | 5 | mixed | no | yes |

#### Evaluation, before (current run)

1585 records · 8 themes · 5 pain points · coverage 19% · 265 request groups

| Theme | Records | Majority | Pain point | Name matches majority |
|---|---|---|---|---|
| Facebook censorship and privacy violations | 201 | concern 76% | yes | yes |
| Account hacked and cannot recover | 20 | concern 100% | yes | yes |
| Profile picture and status privacy customization | 19 | mixed | no | yes |
| Login issues after update | 17 | concern 88% | yes | yes |
| Account suspension without clear reason | 11 | concern 91% | yes | yes |
| Posts shared with incorrect audience despite privacy setting | 10 | mixed | no | yes |
| Screenshot notifications for private chats | 9 | mixed | no | yes |
| Verification code not received during login | 7 | concern 100% | yes | yes |

#### Evaluation, after (segmentation on)

1585 records · 3 themes · 1 pain points · coverage 35% · 248 request groups

| Theme | Records | Majority | Pain point | Name matches majority |
|---|---|---|---|---|
| Account security and data privacy concerns | 536 | concern 98% | yes | yes |
| App is the best social platform for connections | 15 | positive 100% | no | yes |
| Phone number restrictions prevent chat | 5 | mixed | no | yes |
