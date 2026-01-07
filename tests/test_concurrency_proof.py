#!/tmp/midas_venv/bin/python3

import asyncio
import uuid
import requests
from decimal import Decimal
import time
from sqlalchemy import create_engine, text
from concurrent.futures import ThreadPoolExecutor

# --- Configuration ---
API_URL = "http://localhost:8000/api/v1"
DB_URL = "postgresql://postgres:password@localhost:5433/midas_ledger"

def setup_tenant():
    """
    Creates a dedicated tenant for this test run.
    """
    tenant_name = f"ProofTenant_{uuid.uuid4().hex[:8]}"
    payload = {"name": tenant_name}
    
    # Retry logic for Tenant Creation (DB can be busy on startup)
    for attempt in range(5):
        try:
            r = requests.post(f"{API_URL}/tenants", json=payload)
            if r.status_code == 200:
                data = r.json()
                api_key = data["api_key"]
                print(f"Created Tenant '{tenant_name}' with Key: {api_key}")
                return api_key
            
            print(f"  Example: Tenant creation failed: {r.status_code}. Retrying...")
            time.sleep(0.5 * (2 ** attempt))
        except Exception as e:
            print(f"  Exception in setup_tenant: {e}. Retrying...")
            time.sleep(0.5)
            
    print(f"ERROR: Failed to create tenant after retries")
    raise Exception("Tenant creation failed")

def run_concurrency_test():
    print("Starting Concurrency Proof Test...")

    # 1. Setup Tenant
    try:
        api_key = setup_tenant()
    except Exception as e:
        print(f"Setup failed: {e}")
        return

    headers = {"X-API-Key": api_key, "Content-Type": "application/json"}
    
    # Helper for robust account creation
    def create_account(name, code):
        payload = {"name": name, "code": code, "currency": "USD"}
        for attempt in range(5):
            try:
                r = requests.post(f"{API_URL}/accounts", json=payload, headers=headers)
                if r.status_code in (200, 201):
                    return r.json()["id"]
                
                print(f"  Account {name} creation failed: {r.status_code}. Retrying...")
                time.sleep(0.5 * (2 ** attempt))
            except Exception as e:
                 print(f"  Exception creating {name}: {e}. Retrying...")
                 time.sleep(0.5)
        raise Exception(f"Failed to create account {name}")

    # Create Alice
    try:
        alice_id = create_account(f"Proof Alice {uuid.uuid4()}", f"ALICE_{uuid.uuid4().hex[:8]}")
        print(f"Created Alice: {alice_id}")
    except Exception as e:
        print(f"ERROR: {e}")
        return
    
    # Create Bob
    try:
        bob_id = create_account(f"Proof Bob {uuid.uuid4()}", f"BOB_{uuid.uuid4().hex[:8]}")
        print(f"Created Bob: {bob_id}")
    except Exception as e:
        print(f"ERROR: {e}")
        return

    # Fund Alice (Deposit via external cheat by updating DB directly)
    print("Funding Alice directly via DB...")
    engine = create_engine(DB_URL)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE accounts SET balance = 1000.00 WHERE id = :id"),
            {"id": alice_id}
        )
        conn.execute(
            text("UPDATE accounts SET balance = 0.00 WHERE id = :id"),
            {"id": bob_id}
        )
    print(f"Initialized Alice ($1000) and Bob ($0).")

    # 2. Execute Attack
    NUM_TRANSFERS = 50
    TRANSFER_AMOUNT = 1.0
    
    success_count = 0
    fail_count = 0
    
    # Track successful keys
    successful_keys = []

    # Validation counters
    retry_count = 0

    def perform_transfer(i):
        nonlocal retry_count
        idem_key = f"proof_run_{alice_id}_{i}"
        payload = {
            "from_account_id": alice_id,
            "to_account_id": bob_id,
            "amount": TRANSFER_AMOUNT,
            "currency": "USD",
            "idempotency_key": idem_key
        }
        
        # Client-Side Retry Logic for 503 (System Busy)
        max_retries = 6
        for attempt in range(max_retries):
            try:
                res = requests.post(f"{API_URL}/transfers", json=payload, headers=headers)
                if res.status_code == 503:
                    # Exponential Backoff
                    sleep_time = 0.1 * (2 ** attempt)
                    print(f"  ⚠️ [Worker {i}] 503 System Busy. Retrying in {sleep_time}s... (Attempt {attempt+1}/{max_retries})")
                    time.sleep(sleep_time)
                    retry_count += 1
                    continue
                
                return res.status_code, res.text, idem_key
            except Exception as e:
                 print(f"  [Worker {i}] Network Exception: {e}")
                 time.sleep(0.5)
                 
        return 503, "Max retries exhausted", idem_key

    print(f"Starting {NUM_TRANSFERS} concurrent transfers...")
    start_time = time.time()
    
    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(executor.map(perform_transfer, range(NUM_TRANSFERS)))

    duration = time.time() - start_time
    print(f"Finished in {duration:.2f}s")

    for code, body, key in results:
        if code in (200, 201):
            success_count += 1
            successful_keys.append(key)
        else:
            fail_count += 1
            print(f"Transfer failed: {code} - {body}")

    print(f"Success: {success_count}, Failed: {fail_count}")
    print(f"Total Retries due to 503: {retry_count}")

    # 3. Assertions (The Proof)
    print("Verifying Invariants...")
    
    with engine.connect() as conn:
        # Check Balances
        res = conn.execute(text("SELECT id, balance FROM accounts WHERE id IN (:a, :b)"), {"a": alice_id, "b": bob_id})
        balances = {str(row.id): float(row.balance) for row in res}
        
        curr_alice = balances.get(alice_id, 0.0)
        curr_bob = balances.get(bob_id, 0.0)
        
        expected_alice = 1000.0 - (success_count * TRANSFER_AMOUNT)
        expected_bob = 0.0 + (success_count * TRANSFER_AMOUNT)
        
        print(f"Alice: Actual={curr_alice}, Expected={expected_alice}")
        print(f"Bob:   Actual={curr_bob},   Expected={expected_bob}")
        
        assert abs(curr_alice - expected_alice) < 0.001, f"Alice balance mismatch! {curr_alice} != {expected_alice}"
        assert abs(curr_bob - expected_bob) < 0.001, f"Bob balance mismatch! {curr_bob} != {expected_bob}"
        
        # Check Total System Balance (Zero Sum wrt these 2 accounts)
        total_balance = curr_alice + curr_bob
        assert abs(total_balance - 1000.0) < 0.001, f"Money created/destroyed! Total: {total_balance}"
        
        # Check Ledger Entries
        res_entries = conn.execute(
            text("SELECT COUNT(*) FROM ledger_entries WHERE account_id IN (:a, :b)"), 
            {"a": alice_id, "b": bob_id}
        )
        count_entries = res_entries.scalar()
        expected_entries = success_count * 2
        
        print(f"Ledger Entries: Actual={count_entries}, Expected={expected_entries}")
        assert count_entries == expected_entries, f"Ledger entry mismatch! {count_entries} != {expected_entries}"

        # Check Idempotency (Duplicate Keys)
        print("Verifying Idempotency (Replay Attack)...")
        if successful_keys:
            retry_key = successful_keys[0]
            print(f"Replaying successful key: {retry_key}")
            payload = {
                "from_account_id": alice_id,
                "to_account_id": bob_id,
                "amount": TRANSFER_AMOUNT,
                "currency": "USD",
                "idempotency_key": retry_key
            }
            retry_res = requests.post(f"{API_URL}/transfers", json=payload, headers=headers)
            if retry_res.status_code == 200:
                print("Idempotent retry successful (returned 200 OK).")
            else:
                print(f"Idempotent retry failed: {retry_res.status_code}")
                
            res_retry = conn.execute(
                text("SELECT COUNT(*) FROM ledger_entries WHERE account_id IN (:a, :b)"), 
                {"a": alice_id, "b": bob_id}
            )
            count_retry = res_retry.scalar()
            assert count_retry == expected_entries, f"Idempotency failure! Ledger grew from {expected_entries} to {count_retry}"
    
    print("Verifying GET /transfers endpoint...")
    # Verify GET /transfers
    # Should show all successful transfers.
    # We filter by Alice's account ID to test filtering logic too.
    res = requests.get(f"{API_URL}/transfers?account_id={alice_id}&limit=100", headers=headers)
    if res.status_code == 200:
        transfers = res.json()
        print(f"GET /transfers returned {len(transfers)} items.")
        # Alice is the sender in all transfers.
        # So we should see exactly 'success_count' transfers.
        # Note: If some failed with 503, they aren't in the list.
        assert len(transfers) >= success_count, f"Missing transfers in API list! Got {len(transfers)}, expected {success_count}"
        if len(transfers) > 0:
            print(f"Sample Transfer: {transfers[0]}")
    else:
        print(f"GET /transfers failed: {res.status_code} - {res.text}")
        # Fail the proof if the endpoint is broken, as it's part of our "Polish"
        raise Exception(f"Proof Endpoint /transfers failed: {res.status_code}")

    print("✅ CONCURRENCY PROOF PASSED: All invariants hold.")

if __name__ == "__main__":
    try:
        run_concurrency_test()
    except Exception as e:
        print(f"Proof Failed with Exception: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
