# agentify-website (vendored)

`scripts/` and `templates/` from the `agentify-website` skill in
[cognizant-ai-labs/agentic-web](https://github.com/cognizant-ai-labs/agentic-web)
(Apache 2.0, see `LICENSE`), commit `8ed7a3da0faf3b83b3d2990047a47916a0030f33`, unchanged.
The browser runtime from the same commit is in `public/studio/runtime/`, also unchanged.

`scripts/build-studio.mjs` uses `scripts/build_network.mjs` to turn
`studio-src/creator_studio.hocon` into `public/studio/creator_studio.network.json` and to
check it against the manifest.
