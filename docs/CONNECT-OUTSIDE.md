# Connect from outside the VPN

1. First visit: connect VPN, open the model page, confirm a key exists in the environment (`ASCEND_API_MAX`, `ASCEND_API_DEF`, `ASCEND_API_FREE`, or `ASCEND_API_KEY`, highest first, or `DEEPSEEK_API_KEY`). The probe never prints the key.
2. Later, off VPN: run `.venv\Scripts\python.exe -m deck_engine.studio.netprobe`. It reads the same private env file as the studio (`~/.deck-studio/.env`) and pings the model the studio would use (`DECK_STUDIO_LLM_MODEL`, else `deepseek-v4.1-flash`). It never prints the key.
3. `vpn_or_dns` means the company host is unreachable. That is the network, not a bad key. VPN, open the model page, probe again.
4. `mismatch` means the host answered and the model id or session no longer matches. Open the model page again. This happens after a long time away.
5. `ready` on DeepSeek means the public API works from the internet. Do not send customer files to it. The company square stays on VPN.
6. A ready result does not mean the deck passed governance. That is the harness grade.
