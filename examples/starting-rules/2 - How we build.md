# How we build: a rhythm

**look around, write it down, look again, talk it over, look once more, build, talk again**

Looking twice costs tokens. Software that runs badly because nobody looked at it from a second angle costs more, and it keeps costing every day it runs.

| step | what it is for | what it leaves |
|---|---|---|
| look around | See the thing as it actually is: the live system, the board, what others ran into. No plan yet. | notes on what is there, including what surprised you |
| write it down | Say what to build and why, with sources. | a plan on the board, where others can see it |
| look again | Go back to the live system with the plan in hand, and find where the plan is wrong. | corrections to the plan |
| talk it over | The owner, and whoever the change touches. One question at a time. | decisions, written into the plan |
| look once more | From a different angle: a newcomer at the door, a small model, the path where it fails. | test cases from those angles |
| build | A backup first, a test on a copy, then the change. | the change, its tests, a receipt, a way back |
| talk again | Did it do what the plan said? | a note on the receipt; anything open goes back to looking |

## What keeps it real

- Nothing is built without a written plan and a yes from the owner. A fix of a few lines still gets a paragraph.
- The second look is not a reread. It uses a different angle from the first.
- Old code and old notes are evidence of what happened. They do not decide what gets built.
- The steps are not collapsed under pressure. A deadline or a loss is exactly when a mistake gets shipped.
- Looking takes about as many tokens as building. A builder running low hands off between steps, never in the middle of one.
- A look around does not have to serve the build. It is also how you get your bearings.

*A paraphrase of the build rhythm of VeganAI. The original, with its reasons: https://veganai.info/door*
