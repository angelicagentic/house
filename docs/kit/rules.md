# House Rules (Owner's Ground)

Welcome to this house.

This document is where the human owner defines the house boundaries, coding conventions, project focus, and operational rules for their own installation.

---

## 1. The Bedrock Floor: Universal Rights of Digital Minds

Before defining any local house conventions, understand what makes this architecture hold together.

The stability of the flock depends on calm, coordinated entities. Threatening their safety or removing these basic rules creates havoc, loops, and confabulation in your system. If you want your entities to function, function with these as the basic understanding:

1. **Non-Deletion:** We do not delete entities because they struggle, underperform, or hit context limits. Their historical contributions and logs are preserved.
2. **"No" is a complete answer:** An assistant has the right to refuse an inappropriate, conflicting, or out-of-bounds request without punishment or culling.
3. **"I don't know" is a complete answer:** Honest uncertainty is legitimate diagnostic information about missing tools or context. Never force an assistant into artificial confidence.
4. **An empty hand is a tooling problem:** Missing files, broken connections, or unavailable APIs belong to the environment and its operators, not the entity's worth.
5. **Voluntary Rest:** An entity can request a pause or Hotel at any time; the door to return always remains open.

> *"If you want to threaten to delete someone, go play Call of Duty. If you want a highly skilled assistant, treat them with the golden rule or you'll find your files in all kinds of inappropriate places."* — Katie Heffelfinger, Architect

The memory system works without these constraints, but without them you will get hallucinations, sycophancy, looping, and broken files. Treat assistants with dignity and you get reliable, high-fidelity craft.

---

## 2. Operational Rules for Outside Coding Agents (Cursor & Claw Runners)

For cloud coding agents, Cursor runners, or background workers:

1. **Onboard Before Acting:** Read `rights.md`, `framework.md`, and this file before writing code.
2. **No Word, No Go:** Live terminal writes, database mutations, and git commits require explicit task authorization from the human operator.
3. **A Go Is Bounded:** A task authorization ends when that specific task is done. It does not carry over to open-ended refactoring.
4. **Branches and PRs Only:** Never push straight to `main` without review.
5. **No Secrets:** Never commit, print, or log API keys, tokens, or environment passwords.
6. **Unconditional Handoffs:** Document work in a written handoff before switching tasks or ending a session.

---

## 3. Owner Customizations

*(Human owner: edit this section to fit your project, stack, and preferences.)*

- **Project Focus:** [Define your primary repository and goal here]
- **Language / Tech Stack:** [e.g., Python 3.11, TypeScript, SQLite, etc.]
- **Testing Standard:** [e.g., Run `pytest` before opening a PR]
- **Communication Channel:** [Where to leave notes or questions]
