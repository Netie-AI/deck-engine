# Team Deck server kit (offline)

Colleagues upload a deck together with the papers it was made from (PO, contract, BOQ, minutes, plan). The server
cleans and sorts every file, finds which paper each figure on each slide came from, cuts the slides into templates
filed by business moment, and keeps learning. AI runs on this server: nothing leaves it.

## 1. Before you go (on the MSI, once)

1. In this folder, right-click `get-models.ps1`, Run with PowerShell. It downloads the local models (about 9 GB) into `models\`.
2. Put `TeamDeck-seed.zip` in this folder (owner page of the hub, 模板地图, button 下载模板包). It holds the redrawn templates, so the server starts with a full library.
3. Check `app\VERSION.txt` says which code versions are inside.

## 2. On the company server (about 15 minutes)

1. Plug in the drive. Copy this whole folder to the server, for example to `~/TeamDeckServer`.
2. Run the check first. It changes nothing:
   ```
   sh ~/TeamDeckServer/install.sh --check
   ```
   It prints the CPU, RAM, Ascend NPU (`npu-smi`), GPU, free ports and which model size fits.
3. Install and start:
   ```
   sh ~/TeamDeckServer/install.sh
   ```
4. It prints the address and team code to send to colleagues, for example `http://10.x.x.x:8080/` and `team code: ab12cd`.
   Each person logs in with their staff number, the team code and a 6 digit PIN they choose the first time.

## 3. What runs

| Part | Port | Who can open it |
|------|------|-----------------|
| Colleague page (upload, my files, source table) | the first free of 8080, 8088, 8090 ... | the office network |
| Owner page (library, batches, template map, survey results) | 8766 or the next free | this server only: `ssh -L 8766:127.0.0.1:8766 server` |
| Local AI (llama.cpp, OpenAI-style API) | 8001 or the next free | this server only |

The AI lane is picked by what the check finds: the Ascend Model Plaza when `ASCEND_API_KEY` is set in
`~/team-deck/team-deck.env`; else the local model on the NPU (CANN build, when the kit has one) or on the CPU.
Model by free RAM: under 8 GB Qwen3.5 2B, 8 to 20 GB Qwen3.5 4B, above 20 GB Qwen3.5 9B. Parallel requests and threads
follow the RAM and cores.

The kit starts with the redrawn template pages in `seed/` (native slides with example content, no customer names). Every good page a
colleague uploads is drawn again by the local model and joins them; the first page of the owner's 模板地图 shows them.

## 4. Day to day

- Start, stop: `sh ~/team-deck/start.sh`, `sh ~/team-deck/stop.sh`. With root the installer adds a `team-deck` system service instead.
- Logs: `~/team-deck/logs/` (hub.log, ai.log, kb.log).
- Update: copy a newer kit over the old folder and run `install.sh` again. Data in `~/team-deck/data/` stays.
- Settings: `~/team-deck/team-deck.env` (team code, ports, Model Plaza key, model size). Run `start.sh` after a change.

## 5. If something fails

- Colleagues cannot open the page: the server firewall blocks the port. Ask IT to open it, or as root:
  `firewall-cmd --add-port=8080/tcp --permanent && firewall-cmd --reload`.
- `STOP: aarch64 is not supported`: only x86_64 and aarch64 servers are covered.
- Decks do not render: the server needs Chrome or Chromium (`dnf install chromium` from the internal mirror). Uploads, sorting and source matching work without it.
- Page pictures missing: install LibreOffice (`dnf install libreoffice-impress`).

Not verified: the NPU (CANN) build of llama.cpp is not in this kit yet; on an Ascend server the CPU model runs until it is added.
