# Access concept – who may see and do what

Roles and accounts of the operator dashboard "SWaT Operator", what each role may do, how it is set up in
ThingsBoard CE – and what is **not** set up yet.

Accounts are defined in `config/thingsboard.yaml` and created by `python scripts/tbconfig.py bootstrap`.
Passwords are only in each person's `.env` – never in Git.

---

## 1. Roles

| Role | Account | ThingsBoard type | Sees | May do |
|------|---------|------------------|------|--------|
| **System administrator** | `sysadmin@thingsboard.org` | System admin | ThingsBoard itself, no plant data | Manage tenants. **Not** used for daily work |
| **Administrator** (Group 3) | `tenant-admin@simlab.local` | Tenant admin | Everything | Build and change dashboards, device profiles, users; all plant commands |
| **Operator** | `operator@simlab.local` | Customer user (customer `Plant Operations`) | The operator dashboard | Read everything; plant commands (Start/Stop/Auto/Manual/Reset, pumps/valves) |
| **Observer** (Group 2, planned in WI-3) | e.g. `observer@simlab.local` | Customer user | The operator dashboard | **Read only** – no commands |

Principle: **least privilege.** Daily operation uses the operator account, not the administrator. Changes to the
dashboard are done by the administrator and saved to Git (`tbconfig.py export`).

---

## 2. What each role may do

| Action | Admin | Operator | Observer |
|--------|:-----:|:--------:|:--------:|
| See all pages, values, trends, pop-ups | ✅ | ✅ | ✅ |
| Start / Stop / Auto / Manual / Reset | ✅ | ✅ | ❌ |
| Switch pumps and valves (only in Manual mode) | ✅ | ✅ | ❌ |
| Acknowledge alarms (after WI-4) | ✅ | ✅ | ❌ |
| Edit the dashboard, widgets, device profiles | ✅ | ❌ | ❌ |
| Manage users | ✅ | ❌ | ❌ |
| Delete or rename devices | ❌ (never – the bridge creates them) | ❌ | ❌ |

Additional protection that applies to **everyone**, independent of the role (built into the dashboard and the plant):
- Every command needs a **confirmation**, is sent **once**, and the result is shown.
- Pumps and valves can only be switched in **Manual** mode – the dashboard refuses it in Auto, and the simulation
  rejects it too (HTTP 409).
- Every command is visible to all users as **Last command** in the header. The bridge log (Terminal 2) lists every
  command, but **not who** sent it – recording the user is part of WI-6 (audit log).

---

## 3. Current status (dashboard v0.1)

| Item | Status |
|------|--------|
| Administrator account | ✅ works – the dashboard was built and tested with it |
| Operator account | ⚠️ **exists, but sees nothing yet** (see 4) |
| Observer account | ❌ not created yet (WI-3) |
| Read-only view without buttons | ❌ not built yet (WI-3) |

Tested on 03.12.2026 with the operator login: the operator sees **0 devices** and the dashboard "SWaT Operator" is
**not assigned** to the customer `Plant Operations`.

---

## 4. Why the operator sees nothing – and how to fix it

In ThingsBoard CE, a customer user only sees:
1. **dashboards** that are assigned to their customer, and
2. **devices** that are assigned to their customer.

The bridge creates all 70 devices under the **tenant** (not under a customer), and the dashboard was created by the
administrator. So both are missing for the operator.

**Fix (to do in WI-3, decide as a team first):**

| Step | How | Automatic? |
|------|-----|------------|
| Assign the dashboard to `Plant Operations` | `python scripts/tbconfig.py import` (it assigns every imported dashboard to the customer, setting `assign_to_customer: true` in `config/thingsboard.yaml`) – or in ThingsBoard: *Dashboards* → "SWaT Operator" → *Assign to customers* | ✅ with `import` |
| Assign the 70 devices to `Plant Operations` | ThingsBoard: *Entities → Devices* → select all → *Assign to customer* → `Plant Operations`. Or extend `tbconfig.py` / the bridge to do it automatically | ❌ not yet – new task |
| Test | Log in as operator → the dashboard shows live values, commands work | – |

> Customer users can send commands (RPC) only to devices of their own customer. After step 2 the operator can
> also use the buttons.

---

## 5. Observer (Group 2) – the CE limitation

ThingsBoard **CE has no fine-grained roles** ("may read but not send commands"). That only exists in the paid
Professional Edition. Also, in CE a device can belong to **only one** customer.

Options for the observer account (decide in WI-3):

| Option | How | Read-only really enforced? | Effort |
|--------|-----|----------------------------|--------|
| **A. Same customer, read-only dashboard** (recommended for the lab) | Observer is a second user of `Plant Operations`. A copy "SWaT Operator (read-only)" without buttons is assigned only to the observer | **In the UI** yes. Technically the observer could still send commands through the REST API | S |
| B. Observer uses the administrator's screen | Group 2 watches on our laptop during joint sessions | Yes (they don't log in themselves) | XS |
| C. Separate customer "Observers" | Devices can't be shared with a second customer in CE → observer would see no data | – | not possible |

For option A, the remaining gap (API access) is covered by the **lab rules** in WI-3 (no commands from the observer
account; experiments only against the simulation) and should be listed in the WI-6 threat model.

---

## 6. Passwords and secrets

- Passwords: only in `.env` (`TB_TENANT_ADMIN_PASSWORD`, `TB_OPERATOR_PASSWORD`, later `TB_OBSERVER_PASSWORD`).
  `.env` is in `.gitignore`.
- Change the default `sysadmin` password after installation (README section 5).
- The bridge's gateway token (device `SWaT Bridge`) is read from ThingsBoard at start – it is never stored in Git.
- The simulation's API (`127.0.0.1:8000`) has **no authentication** (Group 1 design) – keep it on localhost only.

---

## 7. Decisions to make (→ decisions log in `requirements.md` section 8)

1. May the **operator** switch pumps/valves, or only the administrator?
2. Observer: option **A** or **B** (section 5)?
3. Assign devices to `Plant Operations` by hand or automatically (bridge / `tbconfig.py`)?
