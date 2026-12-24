# Changelog

## [2.3.0](https://github.com/rpvsilva/dotagents/compare/v2.2.0...v2.3.0) (2026-12-24)


### Features

* a skill run stays within the budget you set ([#673](https://github.com/rpvsilva/dotagents/issues/673)) ([611cae3](https://github.com/rpvsilva/dotagents/commit/611cae3767fa7e7c8deeadec311afde9afab57b5))

## [2.2.0](https://github.com/rpvsilva/dotagents/compare/v2.1.0...v2.2.0) (2026-12-18)


### Features

* **remote:** offer a newer runner image on install.sh --update ([#651](https://github.com/rpvsilva/dotagents/issues/651)) ([9bc1841](https://github.com/rpvsilva/dotagents/commit/9bc184113ce298073b7e0b3c830dcf8675969a7b))

## [2.1.0](https://github.com/rpvsilva/dotagents/compare/v2.0.0...v2.1.0) (2026-12-16)


### Features

* **hooks:** tell you at session start when dotagents has an update ([#648](https://github.com/rpvsilva/dotagents/issues/648)) ([811cbd3](https://github.com/rpvsilva/dotagents/commit/811cbd32305965310917dda13f1d19a9a9a9fd0e))
* **install:** save the selection and add install.sh --update ([#646](https://github.com/rpvsilva/dotagents/issues/646)) ([f410921](https://github.com/rpvsilva/dotagents/commit/f410921199f63fda267638155a40fa5bdb90a2f6))
* **opencode:** show the update-check notice as a toast ([#650](https://github.com/rpvsilva/dotagents/issues/650)) ([c921297](https://github.com/rpvsilva/dotagents/commit/c921297b0fd822eb2508885420fd4c5ed28bc1be))
* **pi:** show the update-check notice at session start ([#649](https://github.com/rpvsilva/dotagents/issues/649)) ([3bc5a44](https://github.com/rpvsilva/dotagents/commit/3bc5a4441de03d61247223a5fa560b8d52e16773))

## [2.0.0](https://github.com/rpvsilva/dotagents/compare/v1.0.0...v2.0.0) (2026-12-15)


### ⚠ BREAKING CHANGES

* **install:** a bare ./install.sh no longer installs the personal group; run ./install.sh personal to get it.

### Features

* **codex:** check apply_patch edits for secrets and approve task cleanup ([#633](https://github.com/rpvsilva/dotagents/issues/633)) ([49737ac](https://github.com/rpvsilva/dotagents/commit/49737ac59363ccdc7b973bfd58bde6e9180f4e18))
* **codex:** install Claude's plugins for Codex ([#639](https://github.com/rpvsilva/dotagents/issues/639)) ([800c50c](https://github.com/rpvsilva/dotagents/commit/800c50c0ed446b142530f9dbdd9d537a6f6898af))
* **codex:** save and report Codex sessions in telemetry ([#634](https://github.com/rpvsilva/dotagents/issues/634)) ([1ad63bb](https://github.com/rpvsilva/dotagents/commit/1ad63bb1ef2660601e1afb3d7028fd0c19bd04b6))
* **cursor:** add the agent-identity guardrail and check edits for secrets ([#632](https://github.com/rpvsilva/dotagents/issues/632)) ([c8b5930](https://github.com/rpvsilva/dotagents/commit/c8b593089ce72f9c624b3372541ad755a1be399d))
* **cursor:** save Cursor sessions in telemetry ([#644](https://github.com/rpvsilva/dotagents/issues/644)) ([4feb980](https://github.com/rpvsilva/dotagents/commit/4feb9808d95834670224614ae484d1ca74a3f9b2))
* **evals:** rename OpenCode eval models by remote.models ([#629](https://github.com/rpvsilva/dotagents/issues/629)) ([3987628](https://github.com/rpvsilva/dotagents/commit/39876289f1a3b6ab4d6e20911946e66051c4073d))
* **evals:** run Codex cases through the gateway without a CODEX_API_KEY ([#640](https://github.com/rpvsilva/dotagents/issues/640)) ([31c4191](https://github.com/rpvsilva/dotagents/commit/31c419137430bbc003eaf9d02f81bbb94c5381a1))
* **evals:** run eval cases on OpenCode ([#626](https://github.com/rpvsilva/dotagents/issues/626)) ([efa4f25](https://github.com/rpvsilva/dotagents/commit/efa4f25aa68cae4a1f3b2d972757f48980c2bf7d))
* **evals:** run eval cases on Pi ([#622](https://github.com/rpvsilva/dotagents/issues/622)) ([7fb81fb](https://github.com/rpvsilva/dotagents/commit/7fb81fb6dc7e752de7b8860ea2c697771f9e19e2))
* **opencode:** save and report OpenCode sessions in telemetry ([#625](https://github.com/rpvsilva/dotagents/issues/625)) ([451d6ad](https://github.com/rpvsilva/dotagents/commit/451d6ad9505e693a80d94f72525851b86e0a7ad7))
* **opencode:** wire global instructions, hooks, subagents and MCP servers for OpenCode ([#624](https://github.com/rpvsilva/dotagents/issues/624)) ([91bcee2](https://github.com/rpvsilva/dotagents/commit/91bcee2eda0694ec726ebdcc885cdccaf2aa0390))
* **pi:** install pi-subagents from install.sh when an agent needs it ([#621](https://github.com/rpvsilva/dotagents/issues/621)) ([63d19d9](https://github.com/rpvsilva/dotagents/commit/63d19d9eed816746956d2df31f1f5dead98c2cd5))
* **pi:** run remote-subagents from Pi through pi-subagents ([#618](https://github.com/rpvsilva/dotagents/issues/618)) ([20f1d91](https://github.com/rpvsilva/dotagents/commit/20f1d913c119bd1eba518d41788b8a1224045d78))
* **pi:** save and report Pi sessions in telemetry ([#620](https://github.com/rpvsilva/dotagents/issues/620)) ([a43660a](https://github.com/rpvsilva/dotagents/commit/a43660a03ef862ccb9a840cec7164fa114aa2906))
* **pi:** wire global instructions, hooks, subagents and MCP servers for Pi ([#619](https://github.com/rpvsilva/dotagents/issues/619)) ([c496813](https://github.com/rpvsilva/dotagents/commit/c49681363a30b05068dc2d2baa3990b8c14ccd30))
* **remote:** find the cluster's warm pool, so setup no longer asks for it ([#609](https://github.com/rpvsilva/dotagents/issues/609)) ([d6a5cec](https://github.com/rpvsilva/dotagents/commit/d6a5cecba409bb7f6ee076172b394e43621afe5b))
* **skills:** a shared byline Setting for commits, PRs, issues and comments ([#615](https://github.com/rpvsilva/dotagents/issues/615)) ([cc1f2f1](https://github.com/rpvsilva/dotagents/commit/cc1f2f1d9d2e5e8c7c012e0f60cdf450aa7e9da2))


### Bug fixes

* **codex:** read tool calls inside Codex's code-mode scripts in telemetry ([#635](https://github.com/rpvsilva/dotagents/issues/635)) ([a211c3e](https://github.com/rpvsilva/dotagents/commit/a211c3eae9c739cbfb7fbb605b8460432ab49ce6))
* **codex:** show skill descriptions to Codex and run evals with approvals off ([#642](https://github.com/rpvsilva/dotagents/issues/642)) ([ee55f3a](https://github.com/rpvsilva/dotagents/commit/ee55f3adc9984f84e566f453efe6f27f6f1acd59))
* **evals:** file a model id holding a slash under one folder ([#643](https://github.com/rpvsilva/dotagents/issues/643)) ([fc7f71f](https://github.com/rpvsilva/dotagents/commit/fc7f71f486a62423325dbeb849ef5051fc588607))
* **install:** leave personal out of a bare install ([#645](https://github.com/rpvsilva/dotagents/issues/645)) ([2c683a7](https://github.com/rpvsilva/dotagents/commit/2c683a73fc85f70d7976d8733316675b6603a159))
* **install:** link each skill's links out of skills/ under ~/.agents ([#628](https://github.com/rpvsilva/dotagents/issues/628)) ([7b942ba](https://github.com/rpvsilva/dotagents/commit/7b942ba89211877c656d6947c2c3ad209230b7d0))
* **remote:** add /v1 to the gateway URL for OpenCode's Anthropic API ([#630](https://github.com/rpvsilva/dotagents/issues/630)) ([2ef6397](https://github.com/rpvsilva/dotagents/commit/2ef63974e693c929d4f98df955cc1531cf4fa2a4))
* **scripts:** keep the live ruleset's extra approval for unattributed changes ([#617](https://github.com/rpvsilva/dotagents/issues/617)) ([981cced](https://github.com/rpvsilva/dotagents/commit/981cced3f182f3eeb2b07861d30810ef42c68650))
* **scripts:** let the gate run on pull_request_target again through an Actions policy ([#616](https://github.com/rpvsilva/dotagents/issues/616)) ([6b529ed](https://github.com/rpvsilva/dotagents/commit/6b529ede9fd0a52b380c726e83e5f02ca311ae0b))


### Documentation

* compare what each tool supports in a README table ([#623](https://github.com/rpvsilva/dotagents/issues/623)) ([d95b63e](https://github.com/rpvsilva/dotagents/commit/d95b63ec89a5a20d6603a44abd9478f36cc0f5d0))
* mark Codex allow-task-cleanup as proven ([#636](https://github.com/rpvsilva/dotagents/issues/636)) ([9fc5eb1](https://github.com/rpvsilva/dotagents/commit/9fc5eb14a6b14cb2d30558dcec2e5a35b12e9160))
* mark Codex evals as proven ([#641](https://github.com/rpvsilva/dotagents/issues/641)) ([b10ea88](https://github.com/rpvsilva/dotagents/commit/b10ea88340c51b9135f9207c046260afdcb2f12c))
* mark Cursor skills as supported and explain its missing global instructions ([#631](https://github.com/rpvsilva/dotagents/issues/631)) ([ea62d4c](https://github.com/rpvsilva/dotagents/commit/ea62d4ccf01990773429d3171fbb070f2cd12890))
* mark starting remote runs from Codex as proven ([#637](https://github.com/rpvsilva/dotagents/issues/637)) ([1950512](https://github.com/rpvsilva/dotagents/commit/19505125127aca2026498359ebb09c6ba57bcf99))
* **opencode:** mark starting remote runs from OpenCode as proven ([#627](https://github.com/rpvsilva/dotagents/issues/627)) ([151e263](https://github.com/rpvsilva/dotagents/commit/151e26319332fcbddd2faca8e8a6c123e973d880))


### Tests

* hide this machine's harness CLIs from remote-agent-check ([#638](https://github.com/rpvsilva/dotagents/issues/638)) ([558768c](https://github.com/rpvsilva/dotagents/commit/558768cc01db066f71338feec89413f321844e22))


### Chores

* **ci:** update github actions ([#613](https://github.com/rpvsilva/dotagents/issues/613)) ([5194a5f](https://github.com/rpvsilva/dotagents/commit/5194a5fabb31708b6b7da10caf3b364cb8c607ed))
* **ci:** update github actions to v3.4.0 ([#612](https://github.com/rpvsilva/dotagents/issues/612)) ([baa46a3](https://github.com/rpvsilva/dotagents/commit/baa46a32b5e253874b1e09442483e7c57c58f5eb))
* **remote:** update runner image ([#611](https://github.com/rpvsilva/dotagents/issues/611)) ([99f0c25](https://github.com/rpvsilva/dotagents/commit/99f0c251457dbb3966eef49d196527aec6d04125))
* **scripts:** update shellcheck to v0.12.0 ([#614](https://github.com/rpvsilva/dotagents/issues/614)) ([1b929c8](https://github.com/rpvsilva/dotagents/commit/1b929c84c02465605e93fc832bef718ff4b411aa))

## 1.0.0 (2026-11-26)


### Features

* **adapters:** wire guardrails for Codex and Cursor ([#11](https://github.com/rpvsilva/dotagents/issues/11)) ([dfb61f1](https://github.com/rpvsilva/dotagents/commit/dfb61f152ef707a601da804322f7f7ebc486c0f1))
* add uninstall.sh to undo install.sh ([#172](https://github.com/rpvsilva/dotagents/issues/172)) ([5ff52eb](https://github.com/rpvsilva/dotagents/commit/5ff52ebf7605608a8418f7d2fab3cb4796e17d29))
* **agents:** pin Claude subagent models by role ([#175](https://github.com/rpvsilva/dotagents/issues/175)) ([0062bf3](https://github.com/rpvsilva/dotagents/commit/0062bf3578e7ffa305ef24a9c4d686c17f5780eb))
* Aggregated results page ([#588](https://github.com/rpvsilva/dotagents/issues/588)) ([22f5eee](https://github.com/rpvsilva/dotagents/commit/22f5eee3f082da1dd0fbd29ac37a2be417ab4ee0))
* APM study across the public Groups and a decision ([#590](https://github.com/rpvsilva/dotagents/issues/590)) ([4c39dd1](https://github.com/rpvsilva/dotagents/commit/4c39dd1dd7e9745d793dfb90277a7b5281b84f8f))
* **build-epic:** ask for authorizations in plain words ([#371](https://github.com/rpvsilva/dotagents/issues/371)) ([bd1e6ec](https://github.com/rpvsilva/dotagents/commit/bd1e6ec1bd9f734fe758f3551ed1b1e5fc36f9ad))
* **build-epic:** build an epic into an integration branch ([#249](https://github.com/rpvsilva/dotagents/issues/249)) ([51c4cc1](https://github.com/rpvsilva/dotagents/commit/51c4cc1ec76963e1fb7960bc1c25c5b51def0823))
* **build-epic:** cut orchestrator turns and remote cost ([#543](https://github.com/rpvsilva/dotagents/issues/543), [#544](https://github.com/rpvsilva/dotagents/issues/544), [#545](https://github.com/rpvsilva/dotagents/issues/545)) ([#556](https://github.com/rpvsilva/dotagents/issues/556)) ([8014bd7](https://github.com/rpvsilva/dotagents/commit/8014bd7bf43812bc2147b844528031ec4f6351b9))
* **build-epic:** each build-epic step runs as one tested command ([#202](https://github.com/rpvsilva/dotagents/issues/202)) ([d7b92f6](https://github.com/rpvsilva/dotagents/commit/d7b92f66474d31251af60b3da0200057cecf5235))
* **build-epic:** every run sets up once and reports what it skipped ([#245](https://github.com/rpvsilva/dotagents/issues/245)) ([36a8d34](https://github.com/rpvsilva/dotagents/commit/36a8d347782287da6e49143ac65454d15e96e34e))
* **build-epic:** next.py prepares local reviewers and posts task reviews itself ([#543](https://github.com/rpvsilva/dotagents/issues/543)) ([#562](https://github.com/rpvsilva/dotagents/issues/562)) ([5cfd080](https://github.com/rpvsilva/dotagents/commit/5cfd0806a2ad32c88e6f4e9d18f68a89cba49f07))
* **build-epic:** next.py starts remote implementers itself and --wait collects them ([#557](https://github.com/rpvsilva/dotagents/issues/557)) ([01f49ee](https://github.com/rpvsilva/dotagents/commit/01f49ee10d58a4dfc7650a844d96927113a9451b))
* **build-epic:** next.py starts remote ticket reviewers itself and --wait collects them ([#558](https://github.com/rpvsilva/dotagents/issues/558)) ([e19b74c](https://github.com/rpvsilva/dotagents/commit/e19b74ce1d21d28839133380c53848e92cd39862))
* **build-epic:** plan by write set, cap reviews, handle usage limits ([#177](https://github.com/rpvsilva/dotagents/issues/177)) ([37eccef](https://github.com/rpvsilva/dotagents/commit/37eccefeeeaa33450da58f1cbc96ca70597a35ac))
* **build-epic:** reviewers post their own review bodies ([#247](https://github.com/rpvsilva/dotagents/issues/247)) ([099091e](https://github.com/rpvsilva/dotagents/commit/099091edef7777ce8fe3ee5d5198a9aa09e1a3ba))
* **build-epic:** step D, orchestrator core, next.py and the JSON agent protocol ([#503](https://github.com/rpvsilva/dotagents/issues/503)) ([#540](https://github.com/rpvsilva/dotagents/issues/540)) ([61503a0](https://github.com/rpvsilva/dotagents/commit/61503a09bd097f66a1d14df5fca2a00d28d65ef5))
* **build-epic:** tasks land as commits on the ticket branch ([#502](https://github.com/rpvsilva/dotagents/issues/502)) ([#518](https://github.com/rpvsilva/dotagents/issues/518)) ([8b54ade](https://github.com/rpvsilva/dotagents/commit/8b54adea344bf33bbff055fede261caf7c539e5b))
* **build-epic:** test against the run's base, not the default branch ([#472](https://github.com/rpvsilva/dotagents/issues/472)) ([ea00dca](https://github.com/rpvsilva/dotagents/commit/ea00dca0c4d0784896a74b30871a6529f75ceec3))
* **build-epic:** the orchestrator keeps run state, not run history ([#216](https://github.com/rpvsilva/dotagents/issues/216)) ([3bca25a](https://github.com/rpvsilva/dotagents/commit/3bca25a4955ca01c7ee0c015fc760201497b3fb8))
* **build-epic:** the run's rules are decided once, at approval ([#218](https://github.com/rpvsilva/dotagents/issues/218)) ([2e17583](https://github.com/rpvsilva/dotagents/commit/2e17583127ec864e073dfaba698b3d381f133ff6))
* **build-epic:** write implementer and tuner prompts from one template, here and remote ([#479](https://github.com/rpvsilva/dotagents/issues/479)) ([36808d7](https://github.com/rpvsilva/dotagents/commit/36808d72bb377115a9cf9165e9c6d6bc90fec288))
* **claude:** clearer remote-runs pane, auto-open on a new run, tidier status line ([#121](https://github.com/rpvsilva/dotagents/issues/121)) ([4218cb9](https://github.com/rpvsilva/dotagents/commit/4218cb91c16bfb5e6c0599f4f67fcf093cd3f8fa))
* **claude:** click a remote run to follow its live log ([#114](https://github.com/rpvsilva/dotagents/issues/114)) ([feed8e5](https://github.com/rpvsilva/dotagents/commit/feed8e571a6e1508b2f1b1d91287dcedaa534559))
* **claude:** see all remote runs at a glance ([#100](https://github.com/rpvsilva/dotagents/issues/100)) ([ad57f64](https://github.com/rpvsilva/dotagents/commit/ad57f64433478dd1649f95daaafe03776f2e70f9))
* Clean history check and the switch to public ([#592](https://github.com/rpvsilva/dotagents/issues/592)) ([67494d6](https://github.com/rpvsilva/dotagents/commit/67494d6aaebf36699392d82a3ebcd0d97a2e129f))
* Contributor rules, templates and the gate GitHub enforces ([#581](https://github.com/rpvsilva/dotagents/issues/581)) ([cea6336](https://github.com/rpvsilva/dotagents/commit/cea6336b71d2bbd257b8bacfac9306197cda127c))
* Docs written for anyone ([#582](https://github.com/rpvsilva/dotagents/issues/582)) ([12cf0b2](https://github.com/rpvsilva/dotagents/commit/12cf0b28219721b3f7b4aceee56d935b5c1b60b7))
* Each part says what it needs ([#294](https://github.com/rpvsilva/dotagents/issues/294)) ([471142b](https://github.com/rpvsilva/dotagents/commit/471142b3e176e715ebcb03bc02e905b5cd09bd19))
* **evals:** tool-agnostic evals for skills and agents ([#448](https://github.com/rpvsilva/dotagents/issues/448)) ([2f1ee43](https://github.com/rpvsilva/dotagents/commit/2f1ee43335a21bc64d8ae1c934994e27dc4afa01))
* **hooks:** add guard-merge hook blocking gate bypasses ([#8](https://github.com/rpvsilva/dotagents/issues/8)) ([383c6ac](https://github.com/rpvsilva/dotagents/commit/383c6ac1fc45321b02cd281bb1b115dbac67e93f))
* **hooks:** add guard-secrets for secret files and commits ([#40](https://github.com/rpvsilva/dotagents/issues/40)) ([301d15e](https://github.com/rpvsilva/dotagents/commit/301d15e36459262df674dc4f70b10c04960e1ccc))
* **hooks:** approve deleting branches already merged on GitHub ([#169](https://github.com/rpvsilva/dotagents/issues/169)) ([abef986](https://github.com/rpvsilva/dotagents/commit/abef98689f7f08cbf87be615b45a961577523425))
* **hooks:** approve task-branch cleanup without asking ([#139](https://github.com/rpvsilva/dotagents/issues/139)) ([d3ff1e7](https://github.com/rpvsilva/dotagents/commit/d3ff1e73bbc0e535b90e80f8c95760dc31b40485))
* **hooks:** guard-secrets lets path-only checks through ([#74](https://github.com/rpvsilva/dotagents/issues/74)) ([d263bdb](https://github.com/rpvsilva/dotagents/commit/d263bdb70d5abcec6ec18f2c0a6b9105c04d071b))
* initial dotagents setup with renovate-prs skill ([f7df728](https://github.com/rpvsilva/dotagents/commit/f7df7281aa2cccf0f8962a362043367aa825ff90))
* Install one feature and get exactly what it needs ([#313](https://github.com/rpvsilva/dotagents/issues/313)) ([3f62fa5](https://github.com/rpvsilva/dotagents/commit/3f62fa5c9c33a48e16080239175f7c17b1650f4c))
* Installer-readable frontmatter and skill paths ([#578](https://github.com/rpvsilva/dotagents/issues/578)) ([e633600](https://github.com/rpvsilva/dotagents/commit/e63360029c548a74ce60b3549736a35556309436))
* **install:** install Claude Code plugins from a list ([#15](https://github.com/rpvsilva/dotagents/issues/15)) ([1c88c29](https://github.com/rpvsilva/dotagents/commit/1c88c29aefae0a83e1208814aa429810e40ed753))
* **install:** merge hook and settings snippets automatically ([#12](https://github.com/rpvsilva/dotagents/issues/12)) ([dd149fa](https://github.com/rpvsilva/dotagents/commit/dd149fad53e972c5f312161038664cd91d4053cb))
* Leave-for-human merge guard ([#322](https://github.com/rpvsilva/dotagents/issues/322)) ([12e42a3](https://github.com/rpvsilva/dotagents/commit/12e42a365df9d9f3ddb1dc800bc097319a80ecad))
* live progress view for install.sh and uninstall.sh ([#173](https://github.com/rpvsilva/dotagents/issues/173)) ([079b1b5](https://github.com/rpvsilva/dotagents/commit/079b1b528615766c843ed5d939a121ea169f4652))
* **mcp:** install MCP servers into every tool; add context7 and playwright ([#37](https://github.com/rpvsilva/dotagents/issues/37)) ([0d97d42](https://github.com/rpvsilva/dotagents/commit/0d97d42edfb2452d7cd71c57329c6c8538bdc986))
* measure the build-epic baseline (telemetry, quality yardstick, eval cases) ([#506](https://github.com/rpvsilva/dotagents/issues/506)) ([4b87939](https://github.com/rpvsilva/dotagents/commit/4b8793918bf8f4f8f58bd6afa817eb8431f04d55))
* MIT license and security policy ([#580](https://github.com/rpvsilva/dotagents/issues/580)) ([44f58ed](https://github.com/rpvsilva/dotagents/commit/44f58ed70a7298f518e0dfd8c204ee69395f053b))
* **mods:** add agent-flow, a live org chart of the session's agents ([#526](https://github.com/rpvsilva/dotagents/issues/526)) ([175d867](https://github.com/rpvsilva/dotagents/commit/175d867e04500d6e0898d7fd7cd0472250d0c616))
* **mods:** agent-flow Agents tab as in the plan, its colours, costs, nested children; no tree view ([#531](https://github.com/rpvsilva/dotagents/issues/531)) ([d051e31](https://github.com/rpvsilva/dotagents/commit/d051e3124ff3065cba636faa153178dad1a48535))
* **mods:** agent-flow Agents tab, logs and context gauges ([#527](https://github.com/rpvsilva/dotagents/issues/527)) ([26cc8d0](https://github.com/rpvsilva/dotagents/commit/26cc8d038f0824073fb917f93db36b3e61958d0d))
* **mods:** agent-flow draws an animated band above the prompt in place of its status line ([#548](https://github.com/rpvsilva/dotagents/issues/548)) ([8311a48](https://github.com/rpvsilva/dotagents/commit/8311a487c710a4595e2353d8fe2e251b6b848370))
* **mods:** agent-flow shows remote-agent runs under the agent that started them ([#529](https://github.com/rpvsilva/dotagents/issues/529)) ([7f46c46](https://github.com/rpvsilva/dotagents/commit/7f46c461b379da356fca880eab7c45a5f0819997))
* **mods:** agent-flow's band moves to the status line, drawn by a script the mod ships ([#550](https://github.com/rpvsilva/dotagents/issues/550)) ([f2c505a](https://github.com/rpvsilva/dotagents/commit/f2c505a16d7a65e54caecb0850ba0ac800ea2eb5))
* **mods:** agent-flow's status line names running agents and shows a bar of how many ended ([#542](https://github.com/rpvsilva/dotagents/issues/542)) ([89816f9](https://github.com/rpvsilva/dotagents/commit/89816f9eb099efe615a19349ea77f012a7d9a143))
* Nothing personal ships in a public install ([#310](https://github.com/rpvsilva/dotagents/issues/310)) ([0b8416f](https://github.com/rpvsilva/dotagents/commit/0b8416f6a22678af50908885c5edea8384f247de))
* Parallel merges, batch integration, union resolution, machine default ([#361](https://github.com/rpvsilva/dotagents/issues/361)) ([04b20f0](https://github.com/rpvsilva/dotagents/commit/04b20f096e63b2a4cb60654e6d8e34072a3e0ea6))
* Plan feature interplay before building ([#342](https://github.com/rpvsilva/dotagents/issues/342)) ([6d0240b](https://github.com/rpvsilva/dotagents/commit/6d0240b34455d968b8a7976958db3961823c06b7))
* **release:** cut semver releases from Conventional Commits, build the runner image on main only ([#604](https://github.com/rpvsilva/dotagents/issues/604)) ([2551a43](https://github.com/rpvsilva/dotagents/commit/2551a430c2f4844fcb761e37a077370bd80b46ff))
* Remote agents carry their own instructions ([#289](https://github.com/rpvsilva/dotagents/issues/289)) ([c8bf246](https://github.com/rpvsilva/dotagents/commit/c8bf24636f39b6489d077135714b81613b17703e))
* Remote reviewers and resolvers, declared once per agent ([#317](https://github.com/rpvsilva/dotagents/issues/317)) ([5d9fcc5](https://github.com/rpvsilva/dotagents/commit/5d9fcc5c586f7fac4571d87af20ca8818c24242e))
* **remote-runs:** redesign the run log and tidy the list ([#180](https://github.com/rpvsilva/dotagents/issues/180)) ([f3822b1](https://github.com/rpvsilva/dotagents/commit/f3822b19c4cb397b9211cdebca770b550d1bdab5))
* **remote:** a runner image or warm pool per subagent ([#595](https://github.com/rpvsilva/dotagents/issues/595)) ([05b7e73](https://github.com/rpvsilva/dotagents/commit/05b7e7335d23bf56ba620d6bb947b38c3eb8fbb1))
* **remote:** add runner image for remote agents ([#44](https://github.com/rpvsilva/dotagents/issues/44)) ([14afad4](https://github.com/rpvsilva/dotagents/commit/14afad4ca6f89a464a6b6155a816061b9edb902c))
* **remote:** build the runner image here, publish it public, and let Renovate bump its pins ([#566](https://github.com/rpvsilva/dotagents/issues/566)) ([4e37402](https://github.com/rpvsilva/dotagents/commit/4e374020be99b0facc8611bb4ad64a6f98d28c24))
* **remote:** cap every test command's memory and time ([#255](https://github.com/rpvsilva/dotagents/issues/255)) ([065cd39](https://github.com/rpvsilva/dotagents/commit/065cd39f46e1608e6140be286f9a438f8671efe0))
* **remote:** menus in remote-agent setup through gum ([#603](https://github.com/rpvsilva/dotagents/issues/603)) ([8ec1d8a](https://github.com/rpvsilva/dotagents/commit/8ec1d8a4c532d956725bcf30cd48fcb465826398))
* **remote:** name the API a gateway speaks, and one gateway key for every harness ([#598](https://github.com/rpvsilva/dotagents/issues/598)) ([38b981b](https://github.com/rpvsilva/dotagents/commit/38b981ba1d71fefa3d6d3761bb573e87fff48ef9))
* **remote:** record the caller session in run.json ([#525](https://github.com/rpvsilva/dotagents/issues/525)) ([8f65a13](https://github.com/rpvsilva/dotagents/commit/8f65a130d5029229819c844bb6bf55a55e265d0e))
* **remote:** remote runs keep their records and report what they cost ([#200](https://github.com/rpvsilva/dotagents/issues/200)) ([27c0094](https://github.com/rpvsilva/dotagents/commit/27c009479d381f90c66fc04cc68af519fc6f0858))
* **remote:** run a remote subagent on its local model (--agent) ([#399](https://github.com/rpvsilva/dotagents/issues/399)) ([e500908](https://github.com/rpvsilva/dotagents/commit/e5009083765bc8abf935d9aca37017e5703804b6))
* **remote:** run remote subagents on Claude Code or Codex, through a gateway ([#597](https://github.com/rpvsilva/dotagents/issues/597)) ([cf10619](https://github.com/rpvsilva/dotagents/commit/cf10619d4c21ad83bb47ed1b4b2b1707d18ab535))
* **remote:** run remote subagents on OpenCode ([#600](https://github.com/rpvsilva/dotagents/issues/600)) ([d31e0de](https://github.com/rpvsilva/dotagents/commit/d31e0de7973164b4dec9430312aaacbe4a380c87))
* **remote:** run remote subagents on Pi ([#601](https://github.com/rpvsilva/dotagents/issues/601)) ([c5bc4c1](https://github.com/rpvsilva/dotagents/commit/c5bc4c1e05ecf9dd6f1f38ecb181bf6ff38bfc7d))
* **remote:** same agent setup local and remote: versions recorded, no remote-only instruction, caps sized to the machine ([#403](https://github.com/rpvsilva/dotagents/issues/403)) ([6b86e10](https://github.com/rpvsilva/dotagents/commit/6b86e1024ad4277b2b7fead727dd11722e80cb78))
* **remote:** SSH password or key-file login, sudo docker, sturdier check ([#122](https://github.com/rpvsilva/dotagents/issues/122)) ([5108bd1](https://github.com/rpvsilva/dotagents/commit/5108bd100f8d610200f7e4a2f2bf44bfe1543f8e))
* Renovate live over every chosen pin ([#583](https://github.com/rpvsilva/dotagents/issues/583)) ([0c098ba](https://github.com/rpvsilva/dotagents/commit/0c098baed5bb93f87308df44747d6468bc8ee958))
* Rerun comparison reports the [#181](https://github.com/rpvsilva/dotagents/issues/181) targets ([#320](https://github.com/rpvsilva/dotagents/issues/320)) ([577904c](https://github.com/rpvsilva/dotagents/commit/577904c6442c699a3b56e829306aac868561fc2e))
* **review-pr:** every change is reviewed once, at the right depth ([#221](https://github.com/rpvsilva/dotagents/issues/221)) ([6d2e447](https://github.com/rpvsilva/dotagents/commit/6d2e4476ae82c933dc63e8279f470ac57135f470))
* **review-pr:** one PR reviewer on Sonnet, drop pr-reviewer-light ([#493](https://github.com/rpvsilva/dotagents/issues/493)) ([511212c](https://github.com/rpvsilva/dotagents/commit/511212c9415e380aaf2ba49cf41a4076cd756d23))
* run remote subagents on a cluster, over SSH or in local Docker ([#56](https://github.com/rpvsilva/dotagents/issues/56)) ([5fb2630](https://github.com/rpvsilva/dotagents/commit/5fb2630c9e1ce8cbd56a609732945a8d4c2f8192))
* **scripts:** add gh-runner, to serve CI from self-hosted runners in local Docker ([#88](https://github.com/rpvsilva/dotagents/issues/88)) ([1739263](https://github.com/rpvsilva/dotagents/commit/17392635e4fb7c3464143095a31c7f7d4739705b))
* **scripts:** add remote-agent, to run a subagent on a cluster for compute only ([#48](https://github.com/rpvsilva/dotagents/issues/48)) ([e9076b2](https://github.com/rpvsilva/dotagents/commit/e9076b28c89b25d3694f99f87cc8d0f44db90b71))
* **scripts:** follow a remote run live and resume it afterwards ([#79](https://github.com/rpvsilva/dotagents/issues/79)) ([26473fc](https://github.com/rpvsilva/dotagents/commit/26473fca153d4b56fd1868d3e9d682ebfb7e5e7e))
* **scripts:** open agent PRs as a GitHub App so Rui can approve them ([#5](https://github.com/rpvsilva/dotagents/issues/5)) ([6d3b227](https://github.com/rpvsilva/dotagents/commit/6d3b227f09ba760a58052c3ed56d57069785e868))
* **scripts:** SSH bare mode kills the run on release and never cleans up a live run ([#82](https://github.com/rpvsilva/dotagents/issues/82)) ([29c7b92](https://github.com/rpvsilva/dotagents/commit/29c7b921d216b39631d553e8a1001b2726355fd3))
* Settings, read through one resolver, and the configure skill ([#92](https://github.com/rpvsilva/dotagents/issues/92)) ([9bd1aed](https://github.com/rpvsilva/dotagents/commit/9bd1aedd63cffc58b5d86e553d9a8eb3fc8951d9))
* **skills:** add add-plugin ([#23](https://github.com/rpvsilva/dotagents/issues/23)) ([bb4e96c](https://github.com/rpvsilva/dotagents/commit/bb4e96c795bcd2966d2a95578e2331b356a90f04))
* **skills:** add address-review ([#38](https://github.com/rpvsilva/dotagents/issues/38)) ([5da9eb0](https://github.com/rpvsilva/dotagents/commit/5da9eb0b14c14fe573a89bc7c3ff50bb65f05e1f))
* **skills:** add build-epic with planner, explorer and implementer agents ([#16](https://github.com/rpvsilva/dotagents/issues/16)) ([4a8d85f](https://github.com/rpvsilva/dotagents/commit/4a8d85f08e5417f7ccbbb0a21a71a2e72647f949))
* **skills:** add fix-pr and a shared pr-fixer agent ([#9](https://github.com/rpvsilva/dotagents/issues/9)) ([386e44b](https://github.com/rpvsilva/dotagents/commit/386e44b9c78b97539acfe5c041d545284179a41a))
* **skills:** add remember ([#39](https://github.com/rpvsilva/dotagents/issues/39)) ([6068851](https://github.com/rpvsilva/dotagents/commit/6068851bc4b95f0f04c03fb195213ad8d5cf8a9b))
* **skills:** add review-pr and a read-only pr-reviewer agent ([#13](https://github.com/rpvsilva/dotagents/issues/13)) ([52530fc](https://github.com/rpvsilva/dotagents/commit/52530fc7e0746229fb8d2846b6fca7750fe26cc5))
* **skills:** add security-audit for whole-repo audits with fixes ([#25](https://github.com/rpvsilva/dotagents/issues/25)) ([78b02af](https://github.com/rpvsilva/dotagents/commit/78b02af6cf1d8d3bf72e9533a53ea1910bfb7e83))
* **skills:** add security-reviewer to review-pr ([#24](https://github.com/rpvsilva/dotagents/issues/24)) ([6ca7311](https://github.com/rpvsilva/dotagents/commit/6ca7311d2a8695a39197cd3cf8224888f1faf157))
* **skills:** add ship-pr ([#10](https://github.com/rpvsilva/dotagents/issues/10)) ([f65ba25](https://github.com/rpvsilva/dotagents/commit/f65ba2556f264fdffc1d0caf0684094eee4003db))
* **skills:** add telemetry skill ([#1](https://github.com/rpvsilva/dotagents/issues/1)) ([db2d829](https://github.com/rpvsilva/dotagents/commit/db2d829a74b2317bb73dfd2e3e785f944bd55aff))
* **skills:** add test-tuner, run after every build-epic task; implementers and reviewers watch suite times ([#95](https://github.com/rpvsilva/dotagents/issues/95)) ([b027923](https://github.com/rpvsilva/dotagents/commit/b0279234b4e3c277b0d5e8e59dd8f6cd5e76b047))
* **skills:** add to-epic and tighten build-epic from its first big run ([#18](https://github.com/rpvsilva/dotagents/issues/18)) ([51ad573](https://github.com/rpvsilva/dotagents/commit/51ad57379d8132f3fc6aaf7d1d00991de3a69ac7))
* **skills:** build-epic dispatches from a pinned remote-agent and gets CI before shipping ([#72](https://github.com/rpvsilva/dotagents/issues/72)) ([08666da](https://github.com/rpvsilva/dotagents/commit/08666daf26340c39c0805048bd9f792a39c31164))
* **skills:** build-epic marks tracker issues started and blocked ([#20](https://github.com/rpvsilva/dotagents/issues/20)) ([ad2cb7c](https://github.com/rpvsilva/dotagents/commit/ad2cb7c6031797b3d8ce753209511836096bf143))
* **skills:** build-epic posts the approved plan on each ticket's issue ([#133](https://github.com/rpvsilva/dotagents/issues/133)) ([3054870](https://github.com/rpvsilva/dotagents/commit/3054870282ddb5c23238dcd89206e76710dcb6c6))
* **skills:** build-epic ships one PR per ticket, built from task PRs ([#57](https://github.com/rpvsilva/dotagents/issues/57)) ([18dade4](https://github.com/rpvsilva/dotagents/commit/18dade4621f8aea227b63bb9d32a9550bac037a9))
* **skills:** require real tests in build-epic, flag hollow ones in review ([#19](https://github.com/rpvsilva/dotagents/issues/19)) ([21147e6](https://github.com/rpvsilva/dotagents/commit/21147e691770fd36596e5b0fae6c5756dd362cef))
* **skills:** run build-epic's implementers on a cluster when remote is set up ([#49](https://github.com/rpvsilva/dotagents/issues/49)) ([29f7061](https://github.com/rpvsilva/dotagents/commit/29f70618a72b2186ad04cd2d1b531a5586734151))
* **skills:** run tune-tests' tuner and security-audit's fix implementers remotely ([#176](https://github.com/rpvsilva/dotagents/issues/176)) ([e8812b7](https://github.com/rpvsilva/dotagents/commit/e8812b74a29785a5d9928f10199df83b797a9ada))
* **skills:** security-audit divides big repos into areas and flows ([#26](https://github.com/rpvsilva/dotagents/issues/26)) ([ebf0c49](https://github.com/rpvsilva/dotagents/commit/ebf0c49c42e79eec3cbd9a7d39415c844ee3ef20))
* **skills:** security-audit fixes through epic-implementer tickets, like build-epic ([#30](https://github.com/rpvsilva/dotagents/issues/30)) ([e91704f](https://github.com/rpvsilva/dotagents/commit/e91704f311cf9464095688cd25c3076741c1a056))
* **skills:** split renovate-prs subagent brief and add per-tool fixer agents ([#7](https://github.com/rpvsilva/dotagents/issues/7)) ([a003e46](https://github.com/rpvsilva/dotagents/commit/a003e4640f6e6764ffe205018e3ebe5fb635b636))
* Structured follow-ups, owner-only doc patches and a docs check ([#354](https://github.com/rpvsilva/dotagents/issues/354)) ([17b1def](https://github.com/rpvsilva/dotagents/commit/17b1def4cb09251732d3b73be5c78f2241c86d14))
* **telemetry:** analyse steps to find waste and errors ([#164](https://github.com/rpvsilva/dotagents/issues/164)) ([1362d17](https://github.com/rpvsilva/dotagents/commit/1362d176df8b714fc6670bd6756b298ab1a465a1))
* **telemetry:** compare saved runs per skill over time ([#155](https://github.com/rpvsilva/dotagents/issues/155)) ([86b09b0](https://github.com/rpvsilva/dotagents/commit/86b09b06673ed491d85afc66be935e2a39d10a2a))
* **telemetry:** every run is saved without being asked ([#131](https://github.com/rpvsilva/dotagents/issues/131)) ([d185052](https://github.com/rpvsilva/dotagents/commit/d18505236eae73d4d73285432adee9247dadc1c0))
* **telemetry:** every run reports its full cost and outcomes ([#226](https://github.com/rpvsilva/dotagents/issues/226)) ([f4cb8a7](https://github.com/rpvsilva/dotagents/commit/f4cb8a7d9e8b5c94a68d2fb372b9aa728d3a97eb))
* **telemetry:** judge cost targets per done task ([#370](https://github.com/rpvsilva/dotagents/issues/370)) ([e8afb6c](https://github.com/rpvsilva/dotagents/commit/e8afb6cb8ef896c96795fc8291cab9f0648a7c5d))
* **telemetry:** saved runs record each step ([#132](https://github.com/rpvsilva/dotagents/issues/132)) ([4c6c010](https://github.com/rpvsilva/dotagents/commit/4c6c010e2965c202fb07fd0c65656bbe721bebdd))
* **tests:** opt-in real smoke test per remote backend ([#98](https://github.com/rpvsilva/dotagents/issues/98)) ([ce610fb](https://github.com/rpvsilva/dotagents/commit/ce610fbd0db2c5f490b2fd8e43dbdbca65fbf9fe))
* **tests:** run only the checks covering the changed files, locally and in CI ([#91](https://github.com/rpvsilva/dotagents/issues/91)) ([ef4cb50](https://github.com/rpvsilva/dotagents/commit/ef4cb50c22f82add9daba5bb91947eb8792f51a0))


### Bug fixes

* **agent-flow:** live remote cost, and keep running agents on the chart ([#579](https://github.com/rpvsilva/dotagents/issues/579)) ([be3d017](https://github.com/rpvsilva/dotagents/commit/be3d0172b3995c0c5af974dc172913b292e74bd9))
* **build-epic:** --wait survives a run folder with no reports/, and post keeps --base to re-reviews ([#559](https://github.com/rpvsilva/dotagents/issues/559)) ([f0521e5](https://github.com/rpvsilva/dotagents/commit/f0521e5b8219d9a36b52ec94cc2a34be1574c216))
* **build-epic:** a hub task's base-merge conflict goes to its implementer, not the human ([#514](https://github.com/rpvsilva/dotagents/issues/514)) ([#520](https://github.com/rpvsilva/dotagents/issues/520)) ([85e3a1f](https://github.com/rpvsilva/dotagents/commit/85e3a1fb47737730d2931222297ba93a03516764))
* **build-epic:** a hub task's Writes gains only what it changed, not its base merge's files ([#521](https://github.com/rpvsilva/dotagents/issues/521)) ([#561](https://github.com/rpvsilva/dotagents/issues/561)) ([f90e0f1](https://github.com/rpvsilva/dotagents/commit/f90e0f162ebb877e407f0d80267c1267d4fe5f76))
* **build-epic:** a ticket PR's Merge section names the rules that leave it for the human ([#563](https://github.com/rpvsilva/dotagents/issues/563)) ([205eccf](https://github.com/rpvsilva/dotagents/commit/205eccf2f123d530ee2031cb6952a39c113c3312))
* **build-epic:** an issue's command example is a criterion, tested with the shell's words ([#519](https://github.com/rpvsilva/dotagents/issues/519)) ([#524](https://github.com/rpvsilva/dotagents/issues/524)) ([49b2639](https://github.com/rpvsilva/dotagents/commit/49b2639ee3fee148d888ee37dd45523e8660096f))
* **build-epic:** find capped whatever PATH the test command's shell has ([#509](https://github.com/rpvsilva/dotagents/issues/509)) ([#517](https://github.com/rpvsilva/dotagents/issues/517)) ([580a618](https://github.com/rpvsilva/dotagents/commit/580a6186e0ccf2f59c2b2238dbfe42e4c2c89600))
* **build-epic:** prove a ticket holds its base from the base commit its task PRs merged ([#477](https://github.com/rpvsilva/dotagents/issues/477)) ([2286f16](https://github.com/rpvsilva/dotagents/commit/2286f16a47b0d1b1c8c6f676d02c8a6fdcc591fd))
* **build-epic:** remote implementers write their report to a file and end with the block alone ([#478](https://github.com/rpvsilva/dotagents/issues/478)) ([c81ff86](https://github.com/rpvsilva/dotagents/commit/c81ff86e98979da1d686eeeb26ca5b86d04d21e8))
* **build-epic:** run explorers in parallel before setup records the slots ([#594](https://github.com/rpvsilva/dotagents/issues/594)) ([c17bdbb](https://github.com/rpvsilva/dotagents/commit/c17bdbb2266964998ffda66fdff70888b05a5325))
* **build-epic:** setup fails when the base's suite cannot run or fails ([#508](https://github.com/rpvsilva/dotagents/issues/508)) ([#560](https://github.com/rpvsilva/dotagents/issues/560)) ([6aead84](https://github.com/rpvsilva/dotagents/commit/6aead84e8fe312d965b82bda71792c998dc3e930))
* **evals:** count turns and time over every segment of a resumed Claude run ([#523](https://github.com/rpvsilva/dotagents/issues/523)) ([601406b](https://github.com/rpvsilva/dotagents/commit/601406bfcc57271b9b55e60f164eb1cd13fb566e))
* **evals:** judge the pass rate on the side with fewer judged runs ([#505](https://github.com/rpvsilva/dotagents/issues/505)) ([f16728d](https://github.com/rpvsilva/dotagents/commit/f16728de5a8932cfde9625230aec766de4f2b12c)), closes [#468](https://github.com/rpvsilva/dotagents/issues/468)
* **evals:** keep feature tasks out of test_registry.py in the saved [#402](https://github.com/rpvsilva/dotagents/issues/402) plan ([#512](https://github.com/rpvsilva/dotagents/issues/512)) ([0d942b0](https://github.com/rpvsilva/dotagents/commit/0d942b0db25c4bf6e23dcd290579e4552db4d1a0))
* **evals:** stop on a missing Claude token, and read it from the config folder ([#516](https://github.com/rpvsilva/dotagents/issues/516)) ([b2e6346](https://github.com/rpvsilva/dotagents/commit/b2e6346e1b3a0e2fd1310896d430729c5b173df4))
* **hooks:** approve deleting branches and worktrees already gone ([#170](https://github.com/rpvsilva/dotagents/issues/170)) ([c3b7d9c](https://github.com/rpvsilva/dotagents/commit/c3b7d9cea44be9cabc2d210171a0dde02d3d6ce0))
* **hooks:** judge commands without heredoc bodies, and pushes by the branch switched to ([#43](https://github.com/rpvsilva/dotagents/issues/43)) ([edbcb44](https://github.com/rpvsilva/dotagents/commit/edbcb44ca652534f74575dd16af4eba28fc2d789))
* **hooks:** judge guard-merge by the repo a command cd's into ([#17](https://github.com/rpvsilva/dotagents/issues/17)) ([177148c](https://github.com/rpvsilva/dotagents/commit/177148cc8c651f4512dedb1d2895b2923857fc01))
* **install:** enable listed Claude plugins that were never turned on ([#178](https://github.com/rpvsilva/dotagents/issues/178)) ([5a81608](https://github.com/rpvsilva/dotagents/commit/5a81608e8e1b8cbc13d0c2c459ed653a302c55f8))
* **mods:** agent-flow hides the JSON outcome in a local agent's log too ([#541](https://github.com/rpvsilva/dotagents/issues/541)) ([bf5f4e7](https://github.com/rpvsilva/dotagents/commit/bf5f4e7a7119ccd9be46763ff09e01ef0446ee90))
* **mods:** agent-flow hides the JSON outcome in a run's last message ([#537](https://github.com/rpvsilva/dotagents/issues/537)) ([bb8156d](https://github.com/rpvsilva/dotagents/commit/bb8156d3ebc4803bc9d45d07f6f71f45790c1344))
* **mods:** agent-flow reads a run's summary once when the last message spans lines, prose then JSON ([#535](https://github.com/rpvsilva/dotagents/issues/535)) ([d5306cf](https://github.com/rpvsilva/dotagents/commit/d5306cf90b59571842d01fc5830f789bc7e7c732))
* **mods:** agent-flow shows a context gauge on remote runs and their subagents ([#553](https://github.com/rpvsilva/dotagents/issues/553)) ([ab017e9](https://github.com/rpvsilva/dotagents/commit/ab017e965b1d46a06f59e09b8138d065240b196a))
* **mods:** agent-flow shows a run's last message as written, not as JSON fields; summary.md only when there is none ([#536](https://github.com/rpvsilva/dotagents/issues/536)) ([38dd2a2](https://github.com/rpvsilva/dotagents/commit/38dd2a2ed2c71b807f9156c3aecfdfcb3a399eba))
* **mods:** agent-flow's chart counts a squad from zero once its last one has gone ([#551](https://github.com/rpvsilva/dotagents/issues/551)) ([461ccc4](https://github.com/rpvsilva/dotagents/commit/461ccc4a47d082fa82e7e268d06b1a2b18b37147))
* **mods:** agent-flow's run log draws when a run has no session, says a JSON reply as fields, once, and ends once ([#534](https://github.com/rpvsilva/dotagents/issues/534)) ([84b08bb](https://github.com/rpvsilva/dotagents/commit/84b08bb440452d1cffb074d2950c02e37614041e))
* **release:** changelog lists every commit since the last tag, or the whole history ([#608](https://github.com/rpvsilva/dotagents/issues/608)) ([ae89338](https://github.com/rpvsilva/dotagents/commit/ae8933817be27d12287ca22c425058113342f74f))
* **remote:** ask pods/exec as a subresource in remote-agent check ([#599](https://github.com/rpvsilva/dotagents/issues/599)) ([83a5e5a](https://github.com/rpvsilva/dotagents/commit/83a5e5a9fcb8226a18e6630f2b50e706522c2664))
* **remote:** send the setup trimmed and gzipped, and time its upload apart ([#564](https://github.com/rpvsilva/dotagents/issues/564)) ([#565](https://github.com/rpvsilva/dotagents/issues/565)) ([ceae7c5](https://github.com/rpvsilva/dotagents/commit/ceae7c5d069b1a9f4c529f3d5f2b853d43137932))
* **remote:** smoke-test every harness, read OpenCode's real events, check the warm pool ([#602](https://github.com/rpvsilva/dotagents/issues/602)) ([1891433](https://github.com/rpvsilva/dotagents/commit/1891433bbfe10c970e77546a2318e1a7fe2dac3c))
* **scripts:** make remote-agent --help print usage instead of starting a run ([#179](https://github.com/rpvsilva/dotagents/issues/179)) ([c49b184](https://github.com/rpvsilva/dotagents/commit/c49b1840506a3de915daf09296943ad58c5e3953))
* **skills:** build-epic fixes from the recurring-todos run ([#21](https://github.com/rpvsilva/dotagents/issues/21)) ([728d1e1](https://github.com/rpvsilva/dotagents/commit/728d1e191ee7b04e3b4543d81f73bf2daba2ee02))
* **skills:** security-audit keeps the gain rule in one place, reuses build-epic's merge loop ([#32](https://github.com/rpvsilva/dotagents/issues/32)) ([ad67595](https://github.com/rpvsilva/dotagents/commit/ad67595885ee534f7034ab11bcd91d067600b25a))
* **skills:** security-audit mapper makes the fewest areas the budget allows ([#35](https://github.com/rpvsilva/dotagents/issues/35)) ([dcad2bd](https://github.com/rpvsilva/dotagents/commit/dcad2bd73924ea82a9b2672de04e9a5b50dab790))
* **skills:** security-audit reports only proven findings, no map approval ([#29](https://github.com/rpvsilva/dotagents/issues/29)) ([51ebfe0](https://github.com/rpvsilva/dotagents/commit/51ebfe0ab0ef98802f3d0a442bca3f859e105b03))
* **skills:** security-audit runs at most 4 subagents at once, like build-epic ([#28](https://github.com/rpvsilva/dotagents/issues/28)) ([decbcbc](https://github.com/rpvsilva/dotagents/commit/decbcbcc68d89151714a96a1148554843baa331d))
* **skills:** security-audit runs on subagents only, no scanners ([#27](https://github.com/rpvsilva/dotagents/issues/27)) ([9e3ac75](https://github.com/rpvsilva/dotagents/commit/9e3ac7592e738d9f53bd4064fcdbf653f8da2a4b))
* **skills:** security-audit weighs findings against the attacker's baseline ([#31](https://github.com/rpvsilva/dotagents/issues/31)) ([3724d8e](https://github.com/rpvsilva/dotagents/commit/3724d8efe9a34c6c68b45687bb186b860d82950e))
* **skills:** share rules and subagent steps, renovate-prs follows the merge rule ([#36](https://github.com/rpvsilva/dotagents/issues/36)) ([2fca502](https://github.com/rpvsilva/dotagents/commit/2fca5027da33e376a71b538f22b25e9493df32d3))
* **telemetry:** count remote reviewers among reviewer runs ([#385](https://github.com/rpvsilva/dotagents/issues/385)) ([e74c9e6](https://github.com/rpvsilva/dotagents/commit/e74c9e6a50511cb01e788a5b339b418aedb49364))
* **telemetry:** find the session by ID in any project folder ([#34](https://github.com/rpvsilva/dotagents/issues/34)) ([46179b3](https://github.com/rpvsilva/dotagents/commit/46179b3767498923776df096945e97bfe96702a3))
* **telemetry:** per-ticket time counts only active time; waits on the human stand alone ([#510](https://github.com/rpvsilva/dotagents/issues/510)) ([52a20ce](https://github.com/rpvsilva/dotagents/commit/52a20ce2c8b6aae409d4b6b1abd15e254e42c4f9))
* **tests:** stop 60 s heartbeat stalls and run the suites in parallel ([#94](https://github.com/rpvsilva/dotagents/issues/94)) ([043c416](https://github.com/rpvsilva/dotagents/commit/043c416ed6884169ad8146eaf81999ec987f72b1))


### Documentation

* add a docs index and make the user-facing pages easier to read ([#593](https://github.com/rpvsilva/dotagents/issues/593)) ([ac9808e](https://github.com/rpvsilva/dotagents/commit/ac9808e5d5a39ab75bdb77906e3f9942f0967603))
* add agent communication and Claude features comparison ([#174](https://github.com/rpvsilva/dotagents/issues/174)) ([b593b55](https://github.com/rpvsilva/dotagents/commit/b593b55fc7e367a50330ee9c60124583ab76dd3d))
* add project AGENTS.md and move global instructions to global/ ([88edea9](https://github.com/rpvsilva/dotagents/commit/88edea9d2524f85fe32bb57ed1b359cb1dbadd5e))
* agents stay on their PRs until merged ([#96](https://github.com/rpvsilva/dotagents/issues/96)) ([c23dca9](https://github.com/rpvsilva/dotagents/commit/c23dca946c2dd217c9e7de5aaeccc974ba8a3130))
* build-epic has no task PRs since [#502](https://github.com/rpvsilva/dotagents/issues/502) ([#522](https://github.com/rpvsilva/dotagents/issues/522)) ([2abc51d](https://github.com/rpvsilva/dotagents/commit/2abc51d0c2e2144b9b8488d78a95335faf324694))
* **remote:** per-agent runner images in the user guide ([#596](https://github.com/rpvsilva/dotagents/issues/596)) ([d7f3264](https://github.com/rpvsilva/dotagents/commit/d7f326431e44b5338b373171b81ce442451aaaac))
* rewrite README and add docs/ for newcomers ([#171](https://github.com/rpvsilva/dotagents/issues/171)) ([89e9118](https://github.com/rpvsilva/dotagents/commit/89e911892f2e821d511f8de077645222f8628e96))
* **skills:** apply writing-for-agents to fix-pr and ship-pr ([#14](https://github.com/rpvsilva/dotagents/issues/14)) ([9203041](https://github.com/rpvsilva/dotagents/commit/92030416d292f4714f12ed303ed04835f779dcf9))
* **skills:** configure triggers on turning things off, scopes remote off ([#128](https://github.com/rpvsilva/dotagents/issues/128)) ([a2517e1](https://github.com/rpvsilva/dotagents/commit/a2517e188b270d9b196dbfc8e40136b69e9dbfaf))


### Refactors

* **build-epic:** remove the layers that don't pay ([#501](https://github.com/rpvsilva/dotagents/issues/501)) ([#511](https://github.com/rpvsilva/dotagents/issues/511)) ([f7120b5](https://github.com/rpvsilva/dotagents/commit/f7120b5e1438b458913abfc7db58985ebd5fae63))
* **mods:** agent-flow replaces remote-runs ([#532](https://github.com/rpvsilva/dotagents/issues/532)) ([5ef96ec](https://github.com/rpvsilva/dotagents/commit/5ef96ecf5bc4367bf464fc294b7851f083ed64f2))
* **remote:** make the runner image public, with no repo inside ([#45](https://github.com/rpvsilva/dotagents/issues/45)) ([8f9bd7c](https://github.com/rpvsilva/dotagents/commit/8f9bd7caae37cb0bfb6e08ac105ea7d346d86b38))
* **remote:** move the runner image to the cluster's GitOps repo ([#46](https://github.com/rpvsilva/dotagents/issues/46)) ([6d68f01](https://github.com/rpvsilva/dotagents/commit/6d68f01b78d33a0555df39a18de56f6520ebbe0d))


### Tests

* **evals:** cover the not-logged-in auth stop end to end ([#513](https://github.com/rpvsilva/dotagents/issues/513)) ([#515](https://github.com/rpvsilva/dotagents/issues/515)) ([b3c7498](https://github.com/rpvsilva/dotagents/commit/b3c74983a5f16cf32857996d442e881c78787408))
* faster remote and install suites, five more covered paths ([#97](https://github.com/rpvsilva/dotagents/issues/97)) ([400467c](https://github.com/rpvsilva/dotagents/commit/400467c0d816da2b3fc5a135cb58623d889de689))
* same check results in the sandbox, on the Mac and in CI ([#73](https://github.com/rpvsilva/dotagents/issues/73)) ([621a0de](https://github.com/rpvsilva/dotagents/commit/621a0de49adf14b027be62c8364b5e6d0ad07ebe))


### CI

* add lint, install and repo-rule checks ([#2](https://github.com/rpvsilva/dotagents/issues/2)) ([b90d45a](https://github.com/rpvsilva/dotagents/commit/b90d45a7d95e0465da4f4e07a8300000e02d9352))
* agent-pr-gate job never cancels and only fails when the gate cannot run ([#33](https://github.com/rpvsilva/dotagents/issues/33)) ([cddc7e4](https://github.com/rpvsilva/dotagents/commit/cddc7e4ef9c9dba9aa331af030089b63c9ce8b2b))
* gate locally at merge time, fewer runs ([#41](https://github.com/rpvsilva/dotagents/issues/41)) ([26c367d](https://github.com/rpvsilva/dotagents/commit/26c367d80dcee1808ad8721514c13e587913bf8b))
* gate merges with agent-pr-gate and scripts/merge-pr.sh ([#3](https://github.com/rpvsilva/dotagents/issues/3)) ([e9bbca8](https://github.com/rpvsilva/dotagents/commit/e9bbca848535a7cf661f3bfd5e55c2d9933f9bbb))
* remove the Windows workflow ([#308](https://github.com/rpvsilva/dotagents/issues/308)) ([6a4bed0](https://github.com/rpvsilva/dotagents/commit/6a4bed0b496e667a6f88d441d4733e103981aa4c))
* run the gate on every push and wait for CI, so a push never leaves a PR without a gate status ([#42](https://github.com/rpvsilva/dotagents/issues/42)) ([3c12066](https://github.com/rpvsilva/dotagents/commit/3c12066e104b3654a4ae7b9b40af1bfe74bff5d8))
* run the gate only when a PR becomes ready or is reviewed, never wait for CI on a runner, cap every job's time ([#307](https://github.com/rpvsilva/dotagents/issues/307)) ([1b82da2](https://github.com/rpvsilva/dotagents/commit/1b82da20abada217510018aed58e39ea24229b5a))
* skip draft PRs, and run only the Python test folders a change touches ([#234](https://github.com/rpvsilva/dotagents/issues/234)) ([5d66b84](https://github.com/rpvsilva/dotagents/commit/5d66b8438f73398dfc122b6bd15689cb0390ba1a))
* test on Windows; fix telemetry and install.sh there ([#6](https://github.com/rpvsilva/dotagents/issues/6)) ([8bbaaec](https://github.com/rpvsilva/dotagents/commit/8bbaaec8263ec14f1bb402b46e08ba5a1cd13761))


### Chores

* **ci:** remove the self-hosted runners ([#93](https://github.com/rpvsilva/dotagents/issues/93)) ([444df8b](https://github.com/rpvsilva/dotagents/commit/444df8bc36b68c99435209854927451b0af49be2))
* **ci:** update github actions ([#585](https://github.com/rpvsilva/dotagents/issues/585)) ([f495659](https://github.com/rpvsilva/dotagents/commit/f4956594e7e6cdf8d4a24318a1e799caca2045af))
* **ci:** update github actions to v7 ([#587](https://github.com/rpvsilva/dotagents/issues/587)) ([314a419](https://github.com/rpvsilva/dotagents/commit/314a4191a78b063cc305191376bade43ff18b9cc))
* **release:** leave CHANGELOG.md as the bare header release-please expects ([#606](https://github.com/rpvsilva/dotagents/issues/606)) ([a642a0f](https://github.com/rpvsilva/dotagents/commit/a642a0f24ef31560832f043ada446446d7a6c661))
* **remote:** update the runner image to v2.1.327 ([#586](https://github.com/rpvsilva/dotagents/issues/586)) ([f2f8748](https://github.com/rpvsilva/dotagents/commit/f2f8748c6cb1e11ddaa7ffddaf2424fe8bb20e6d))
* **remote:** update the runner image to v2.1.329 ([#589](https://github.com/rpvsilva/dotagents/issues/589)) ([d2439d7](https://github.com/rpvsilva/dotagents/commit/d2439d712c6d6b0f3e6d0266f1d00d0d20d26c69))
