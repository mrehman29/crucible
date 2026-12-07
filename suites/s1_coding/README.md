# S1 Coding

S1 presents small standard-library repositories and asks an agent to inspect, edit, test, and finish. The workspace tools are confined to a temporary copy; hidden tests are never included in prompts. Tasks and their variants are deterministic for the supplied seed. Use `n_tasks: 42`, `sandbox: auto`, and a new run id after changing task files. `trusted_local` is for local grader tests only.
