# payment_sandbox/: Mock Payment System

Planned: simulates payment execution, such as a UPI-style flow. **No real money moves and no real payment network is contacted.**

Accepts only single-use authorization tokens issued by the gateway and bound to payee, amount and mandate. Rejects everything else, including direct calls from the agent.

> Status: placeholder (Phase 0). Implementation: Phase 3.
