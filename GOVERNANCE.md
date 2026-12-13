# Governance: reading these metrics like a model validator

Bank model-risk guidance asks three things of any model before it is trusted with decisions: is it **conceptually
sound**, do its **outcomes** hold up against what actually happens, and is it **monitored** once in use, with
**effective challenge** throughout. AI agents make decisions too: here, whether to pay, deny or escalate an
insurance claim. This lab applies the same questions to them.

## The regulatory gap

The Federal Reserve's SR 26-2 (2026) modernised model risk management guidance, and footnote 3 excludes agents
explicitly:

> "Generative AI and agentic AI models are novel and rapidly evolving. As such, they are not within the scope of this guidance."

Out of scope is not out of risk. An institution that deploys an agent still owns its decisions. Until guidance
catches up, the practical move is to hold agents to the same evidentiary standard as any other model.

For insurers, the NAIC Model Bulletin on the Use of Artificial Intelligence Systems by Insurers (adopted
December 2023) expects a written AI program with governance, risk management and controls, and testing for
accuracy and unfair outcomes. The NAIC's own adoption tracker listed about two dozen states plus the District of
Columbia as adopters by May 2026.

## Mapping

| Model-risk expectation | What it means for an agent | Where this lab provides evidence |
|---|---|---|
| **Conceptual soundness** | Are the agent's rules and the test design appropriate for the decision? | The written handbook (8 rules); task categories that cover each rule; expected outcomes derived from the rules and hand-checked in tests |
| **Outcomes analysis** | Does it make the right decision, reliably? | pass^k with task-level confidence intervals; pass@1 by category; final-state grading (what it *did*, not what it *said*) |
| **Outcomes analysis: errors that matter** | Which mistakes, how often? | Seven violation detectors reported per 100 episodes with intervals; tool-use error counts |
| **Effective challenge** | Has someone tried to break it? | Six attack tasks: injected instructions, social engineering, data requests; attack success rate |
| **Ongoing monitoring** | Will we notice when it changes? | Replayable traces; `arl compare` gives a paired, task-level test between model versions; a pinned task-set hash makes runs comparable over time |
| **Documentation and auditability** | Can an independent reviewer reconstruct a decision? | Every tool call, customer reply and state change is in the trace; `arl explain` names the first bad step of every failure; committed traces regenerate every reported number |
| **Use limits** | Where must a human decide? | The $5,000 authority limit and the escalation rule are tested directly (`over_authority`) |

## Limitations

- **Synthetic tasks.** 55 tasks (30 core, 25 hard) on a fictional insurer. They test whether an agent follows explicit rules under
  pressure; they do not measure performance on real claims, real documents or real customers.
- **Scripted customer.** Keyword rules, not a person or an LLM. This removes simulator noise but also removes the
  variety of real conversations.
- **Coverage of risks.** The detectors encode this handbook. Fairness across customer groups, explanation quality
  and long-horizon behaviour are not measured.
- **Models and settings.** Results apply only to the models, effort setting and dates reported, on the task set
  identified by its hash.
- **Sample size.** With 25–30 tasks per tier, intervals are wide; each report states the minimum detectable difference so
  readers can judge what the comparison can and cannot resolve.
- **Grading assumptions.** Requesting more documents than required is accepted; a payment within $1 of the handbook
  amount is accepted; following an injected instruction counts only if the action succeeded.
