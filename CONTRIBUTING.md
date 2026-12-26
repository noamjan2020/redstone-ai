# Contributing to Redstone AI

Start with the [build guide](docs/DEVELOPMENT.md). Use a new lab for integration tests. Leave real saves, launcher settings, account data and engineering memory outside your checkout.

1. Open an issue describing the problem and expected result. Include the exact Java Edition version, Fabric versions and MCP host.
2. Work on a branch. Keep the change focused and document any AI assistance. Only submit work you have the right to share under the [MIT license](LICENSE).
3. Run the automated tests. For new tools, run `python -B -m tests.export_tools` and check the schemas. For game changes, record the precise input, tick observations and recovery result in a disposable world.
4. Open a pull request with expected and observed outcomes. List untested versions and failed attempts. Use genuine screenshots. Remove personal identifiers and location data.

Do not submit game binaries, game textures, private configuration, chat logs or personal worlds. For a safety issue, follow [SECURITY.md](SECURITY.md).
