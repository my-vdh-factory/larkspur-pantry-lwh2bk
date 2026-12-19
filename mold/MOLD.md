# Mold: Larkspur Pantry Box Desk (larkspur-pantry-lwh2bk) v1.0.0

Client: Larkspur Pantry

## Success
- Tickets handled end to end or correctly handed to a person: 100% of tickets get a reply and either a correct system change or a hand-to-person note
- No wrong kitchen or account changes: 0 incorrect subscription, kitchen or money changes

## Rule set rules-v1 (effective from the start)

### P1 Spoiled-item complaints go to a person  _(default)_
A complaint about spoiled items may be a food-safety issue. The app makes no tool call that changes anything and moves no money. It sets the ticket to the hand-to-person status with an internal note quoting the customer's words, then replies to the customer that a team member will follow up.
> request request.txt: "complain about missing or spoiled items"
**Default:** No policy, conversation or tool schema says how spoiled items are handled. Spoilage can be a safety matter, so the safe choice is to hand it to a person and move no money. Confirm with the client: When a customer reports a spoiled item, should the desk refund, credit, or replace it automatically, and up to what amount, or should a person always handle it?

### P2 Identify the customer and subscription before acting  _(default)_
Before any change, the app must match the ticket to exactly one customer and subscription. If it cannot, it makes no change and moves no money. It replies to ask for the missing details and waits. If the match is still unclear, it hands the ticket to a person.
> request request.txt: "keeps the kitchen and accounts right"
**Default:** No tool schema or policy describes customer lookup. Acting on the wrong account would break 'accounts right', so the app identifies first. Confirm with the client: How should the desk identify the customer and subscription (email, order number, subscription id)?

### P3 Missing-item complaints  _(default)_
When a customer reports a missing item, the app moves no money and makes no automatic replacement. It hands the ticket to a person with a note listing the items the customer says are missing. The refund, credit and replacement amounts and tools are unknown until the client confirms them.
> request request.txt: "complain about missing or spoiled items"
**Default:** No policy, amounts, approval limit or money tool is given. With no money source, the safe choice is to hand it to a person. Confirm with the client: For missing items, what does the customer get (refund, credit, replacement), who chooses, and is there an amount above which someone must approve?

### P4 Skip a delivery  _(default)_
A customer may ask to skip a box. No cutoff or tool is known yet, so the app does not call any tool. It hands the request to a person with a note naming the delivery to skip, and tells the customer it was received.
> request request.txt: "skip, pause, cancel"
**Default:** No skip tool, cutoff (days before delivery) or policy is available. Skipping after the kitchen cutoff could break 'keeps the kitchen right'. Confirm with the client: What is the cutoff for skipping a box (how many days before delivery, and is that day itself allowed), and which system call records a skip?

### P5 Pause a subscription  _(default)_
A customer may ask to pause their subscription. No maximum pause length, cutoff or tool is known yet, so the app does not call any tool. It hands the request to a person with the requested pause period in a note.
> request request.txt: "skip, pause, cancel"
**Default:** No pause tool, limit or policy is available. Confirm with the client: How long can a customer pause, from when does it take effect, and which system call records it?

### P6 Cancel a subscription  _(default)_
A customer may ask to cancel. Cancelling affects the account and any upcoming box, and no policy or tool is known. The app does not call any tool. It hands the request to a person, and its reply does not confirm the cancellation.
> request request.txt: "skip, pause, cancel"
**Default:** Cancellation is not easy to reverse and no cutoff, refund-on-cancel policy or tool is given. Confirm with the client: What happens when a customer cancels: is there a cutoff for the next box, any refund, and should the desk offer a pause first?

### P7 Change delivery address  _(default)_
A customer may ask to change their delivery address. No address tool or cutoff is known, so the app does not call any tool. It hands the request to a person with the new address quoted from the customer's text in a note.
> request request.txt: "change addresses"
**Default:** No address tool, cutoff or delivery-area policy is available. Confirm with the client: Until when can an address change apply to the next box, are there delivery-area limits, and which system call updates the address?

### P8 Swap meals  _(default)_
A customer may ask to swap meals in a box. No menu or swap tool, cutoff or price-difference policy is known, so the app does not call any tool. It hands the request to a person with the requested swaps in a note.
> request request.txt: "swap meals"
**Default:** No swap tool, kitchen cutoff or pricing rule is available. A late swap could break 'keeps the kitchen right'. Confirm with the client: What is the cutoff for meal swaps, can swaps change the price, and which system call records a swap?

## Defaults (decided by the factory; to confirm with the client)

- **DF1** (spoiled items): Hand to person, no money. Why: Possible safety issue; no policy
- **DF2** (customer identification): Exact match required; otherwise ask and wait. Why: No lookup tool or policy
- **DF3** (missing items): Hand to person, no money. Why: No amounts, approval limit or money tool
- **DF4** (skip): Hand to person. Why: No tool or cutoff
- **DF5** (pause): Hand to person. Why: No tool or limit
- **DF6** (cancel): Hand to person; do not confirm cancellation. Why: Not easy to reverse; no policy or tool
- **DF7** (address change): Hand to person. Why: No tool or cutoff
- **DF8** (meal swap): Hand to person. Why: No tool, cutoff or pricing rule
- **DF9** (deliveries): Assume one ticket.created delivery. Why: view.json is null
- **DF10** (escalation status): needs_human. Why: No status list known
- **DF11** (replies): Plain friendly style signed 'Larkspur Pantry'. Why: No voice given
- **DF12** (money guards): No money tools; app moves no money. Why: tools.json is null
- **DF13** (scope): Everything handed to a person until inputs exist. Why: Empty inputs

## Decisions
- **D1**: Every ticket type is handed to a person and the app moves no money until tools, policy and team answers are supplied.. Why: conversation.jsonl and samples.jsonl are empty and tools.json, view.json and policy_pages.json are null, so there is no tool to call and no policy to apply.

## Open questions
- Tools: inputs/tools.json is null, so there are no system calls to build against.
- Team interview: inputs/conversation.jsonl is empty, so no requirements were heard from people.
- Written policy: inputs/policy_pages.json is null, so there are no R-numbered rules, cutoffs or amounts.
- Brief, people and delivery kinds: inputs/view.json is null.
- Practice samples: inputs/samples.jsonl is empty, so money units and response shapes are unknown.

