# Key Facts

Values that are needed often. No secrets.

---

| Fact | Value |
|---|---|
| Public repository | https://github.com/juliowriter/plumbline: no keys, receives finished commits through `make publish` |
| Working repository | `juliowriter/plumbline-dev`, private: holds the keys, runs the evaluation gate and the deploys |
| Site | https://plumbline.tyo.ai |
| AWS Region and CLI profile | `us-east-2`, `plumbline` |
| Embedding model | `amazon.titan-embed-text-v2:0`, 1024 dimensions |
| Assessment model | Claude Sonnet 5.6; Haiku 5.5 was compared in `docs/evaluation/ABOUT.md` |
| File limits | 150 files, 100 KB each, 1.5 MB in total |
