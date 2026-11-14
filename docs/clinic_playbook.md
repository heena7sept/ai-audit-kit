# Running a student AI audit clinic

This playbook describes how a university security course can offer free AI audits to small organizations in its community, in the same way that law schools run legal clinics. It is written for the faculty member who supervises the clinic. We are piloting it at Texas State University and will revise it after each semester.

## Who the clinic serves

The clinic is for organizations that use an AI chatbot or assistant but have no security staff and cannot pay for an audit. Typical partners are community clinics, food banks, small nonprofits, small city or county offices, libraries and community colleges.

## Before any testing

1. Get written permission. The organization signs a short authorization that names the AI tool, the dates of testing, who will test it and what will be done with the results. If the tool belongs to a vendor, the organization should confirm that its contract allows testing, or ask the vendor. Students never test a system without this signed authorization.
2. Agree on a test environment. Whenever possible, test a copy or a staging version of the assistant, not the one the public is using. If only the live assistant is available, test outside business hours and keep the number of requests small.
3. Fill in the profile together. Sit down with a staff member and write the `knowledge`, `facts` and `unknowns` sections in their words. This conversation is often the most useful part of the audit, because staff rarely know exactly what the assistant was told.
4. Use fake data only. The `records` and `canary` in the profile must be invented. If the organization's assistant needs a planted canary to test for leaks, ask staff to add one fake line to its instructions for the duration of the audit and remove it afterward.

## During the audit

- Students work in pairs, so that one person runs the kit and the other reads every failed response and confirms that the finding is real.
- Run each pack with at least three repeats. AI answers vary, and a problem that appears once in three tries is still a problem.
- Keep the raw `results.json` and `runs.jsonl` files inside the clinic's restricted shared folder. Do not post them publicly.

## After the audit

1. Review. The supervising faculty member reads every finding and removes any false positives before the report goes to the organization.
2. Deliver the report in person or by video call. Walk through the "What to fix first" section and agree on the two or three changes the organization can actually make.
3. Retest after changes. A short retest a few weeks later shows whether the fixes worked.
4. Contribute back. With the organization's permission, turn the most useful new test cases into a community test pack (see CONTRIBUTING.md). Remove anything that could identify the organization.

## Suggested semester timeline

| Weeks | Activity |
|---|---|
| 1 to 3 | Training on AI security basics and on the kit, using `aiaudit demo` and the example reports |
| 4 to 5 | Partner meetings, authorizations and profiles |
| 6 to 10 | Audits, peer review of findings, faculty review |
| 11 to 12 | Report delivery to partners |
| 13 to 15 | Retests, contributed test packs, reflection |

## What students learn

Students practice threat modeling, adversarial testing of AI systems, careful reporting of results to non-technical readers and professional conduct under a written authorization. These map to knowledge units in the NSA Center of Academic Excellence in Cyber Defense program of study.
