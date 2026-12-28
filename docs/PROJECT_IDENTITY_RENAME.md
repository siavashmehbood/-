# Explicit project identity, rename and goal continuity

The existing CognitivePipeline / UserModel now distinguish:
- An explicit owned name declaration (e.g. «اسم پروژه من آذر است») selects
  that project. A different name is not automatically a rename and must not
  copy another project's goal.
- A clear rename of an existing owned or explicitly named project
  («نام پروژه آذر را به سپهر تغییر دادم»; «نه اسم پروژه سپهره، هدفش تغییر
  نکرده») changes the display name on the existing durable identity.

Before this change the latter audit returned the assistant's own IRAN name,
kept the old project name and retrieved an unrelated goal for the new name.
Now the original key for the project and all goal versions stays intact.
An explicit rename relation in the existing UserModel semantic store maps
exact historical aliases to the stable original project. The current profile,
single and compound recalls, named goal updates and goal history use this
mapping; the raw history remains available. No duplicate project or goal
copy is created. A newly selected project without a goal returns unknown
instead of inheriting the previously discussed project's goal.

An explicit old-name rename can update a non-current project without changing
the user's currently selected project. Unknown old names, collisions with
other known projects, and missing current-project references require
clarification rather than merging or inventing identities. Rename back to
a former name is supported. Named goals and corrections continue using the
same UserModel durable store and conversation goal-version storage.

Scope: bounded one-token Persian/Latin project names and explicit rename
syntax; use a separated «است» for names ending in ه, where colloquial copula
is ambiguous. A rename with a separate explicit goal change should be sent
as two statements; this route preserves rather than guesses a new goal.
No arbitrary entity merge, general coreference or external model.

Public-runtime regression tests use the original audit, unrelated concurrent
project names, held-out Persian and Latin names, case variants, explicit
switch and rename-back, former/current aliases, collision/unknown rejection,
durable profile, goal versions, real restart and no second semantic goal
subject. The old and new names resolve to one project; this is a focused
persistent identity improvement, not general conversational intelligence.
