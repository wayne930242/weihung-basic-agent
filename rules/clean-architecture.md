# Clean Architecture

- When the code lacks a capability the spec needs, add it on the same branch; never bend the spec to the code.
- Choose the design that is hard to get wrong: wrong states cannot be represented, and a mistake fails at build, at startup or in a unit test instead of waiting for an integration test.
- A file of about 1,100 lines is too large: before changing one, plan its split by responsibility. Commit refactoring and features separately.
- Business correctness beats "behaviour unchanged": fix a wrong behaviour found during a move in its own commit, with a red test first.
- Before planning a data migration, check that production has that data.
- Report these smells in code you touch instead of refactoring on sight: god object, circular dependency, wrong abstraction level, leaky abstraction, dead code.
- Apply the structure rules below only where the repository already follows them; otherwise match its existing patterns.

## Structure Rules

- One export per file for major components. Barrel files (index.ts) only at module boundaries.
- Dependency direction: handlers -> services -> repositories. Never reverse.
- Config at the edges. No hardcoded values in business logic.
- Error types per domain. No generic "Error" or string throws.
