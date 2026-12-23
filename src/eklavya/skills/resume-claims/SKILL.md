---
name: resume-claims
description: "Turn the learner's résumé(s) into practice: list every claim, project and technology an interviewer could probe, mark how well they can defend each, and drill the weak ones. Read it when the learner shares or mentions a résumé, prepares for interviews, or asks what they could be asked about their own work."
---

# Résumé claims

Interviewers ask about what is on the résumé first. Every line is a promise the learner must be
able to explain, defend and extend.

## Steps

1. **Find the résumés.** Uploaded files are under `/workspace/uploads/` (PDFs have a `.txt` next
   to them); some learners keep versions under `/workspace/resumes/`. Read every version. Note
   where versions disagree (different numbers for the same project, a tool on one and not the
   other) and ask which is true; never guess a number.
2. **Write the claim list** to `/workspace/resume_claims.md` (write a new dated file, e.g.
   `resume_claims-2026-12-24.md`, if one exists): a table with
   claim | technologies | what an interviewer would ask | evidence they have given | status
   where status is `solid`, `shaky` or `cannot defend yet`. Include the obvious follow-ups (why
   this design, what failed, the numbers, what you would do differently, scale it 10x).
3. **Go through it with them** a few claims at a time: ask the interviewer's question, let them
   answer, grade the answer (`grade` with a rubric), and update the status in the file.
4. **Close the gaps:** a technology or concept they cannot defend becomes curriculum (use the
   `add-track` skill to add it to the right track) and a review
   (`schedule_review(concept, what was missing, curriculum_concept=...)`).
5. **Keep it honest:** if a claim cannot be defended and cannot be learnt in time, say so and
   suggest rewording it. Never help invent experience.

Their résumé is part of the syllabus: weave these claims into regular sessions, not only into
interview prep.
