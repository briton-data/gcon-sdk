# Examples

Short scripts that show the SDK end to end. Each one submits a real job, so they need a GCON account and an API key.

| Script | What it shows |
|---|---|
| [`01_submit_and_check_receipt.py`](01_submit_and_check_receipt.py) | Submit a job, wait for it to finish, read its receipt and act only on a `verified` verdict. |
| [`02_replicated_job.py`](02_replicated_job.py) | Run a job on two independent nodes, check that the replicas agree within a cosine-similarity tolerance, then check the receipt verdict. |
| [`jobs/embed_demo.py`](jobs/embed_demo.py) | The job example 02 runs, and a dependency-free input for `gcon-simulate` (see the README). |

## Before you run them

1. Create an account and an API key. See [Get an API key](../core/sdk/README.md#get-an-api-key).
2. Install the SDK from the repository root:

   ```bash
   pip install -e core/sdk/
   ```

3. Make sure you have a worker (`client.request_workers(1)`, or enroll your own; example 02 needs two free ones).
4. Set your service URL and API key. Keep the key out of source control.

   ```bash
   export GCON_URL="<your GCON service URL>"
   export GCON_KEY="gcon_..."
   ```

   On Windows PowerShell:

   ```powershell
   $env:GCON_URL = "<your GCON service URL>"
   $env:GCON_KEY = "gcon_..."
   ```

## Run

```bash
python examples/01_submit_and_check_receipt.py
python examples/02_replicated_job.py
```

Each script exits with an error unless the result is `verified`. Jobs may be billed according to your plan.
