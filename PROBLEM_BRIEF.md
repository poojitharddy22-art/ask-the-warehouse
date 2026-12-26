# Ask the Warehouse: Problem Brief

> Practice scenario. The customer and all data are invented.

## Customer
Head of sales at an online home-goods shop.

## What they told us
"Every question about the numbers goes to one analyst, and we wait two days.
Last month two people brought two different revenue numbers to the same meeting.
Can we just ask the data in English?"

## The real problem
The two revenue numbers hurt more than the two-day wait. A slow answer delays a decision, but a wrong one can cause a bad decision, and people stop trusting the data. A faster tool without one agreed definition of revenue would only spread wrong numbers sooner.

## What we still need to ask
1. What counts as revenue? Is it before or after discounts, and are cancelled and returned orders included?
2. Which ten questions do you ask most often, and what decisions depend on them?
3. Who owns these definitions, and who should be told when an answer looks wrong?

## First version (two weeks)
In scope:
- Answer sales questions in plain English from three tables
- Always show the SQL behind the answer
- Never change any data

Not in scope yet:
- Profit, because the warehouse holds no cost data. The tool refuses instead of guessing.
- Logins and access rules, because the first version runs on one computer with invented data.

## How we will know it works
Measure: the share of unseen questions answered correctly every time, over three runs.
Target for use without a person checking the SQL: at least 95%, on a much larger test.
Result so far: 7 of 8 (88%). Good enough for a trial where someone reads the SQL, not for unchecked use.

## Biggest risk
A query runs fine, returns the wrong number, and someone makes a decision with it.
Our protection: Python checks every query and result, the tool refuses when it cannot find an answer that passes, and the SQL is always shown so a person can check it.

## Results
On the six questions used while building:

| Version | Right | Wrong but looks fine | Error or refused |
|---|---|---|---|
| V1: table names only | 0/6 | 3 | 3 |
| V2: + business rules | 3/6 | 2 | 1 |
| V3: + guardrails | 5/6 | 1 | 0 |
| V4: + clearer rule | 6/6 | 0 | 0 |

On 8 unseen questions, asked three times each, V7 got 7 of 8 right every time and 23 of 24 answers correct.
