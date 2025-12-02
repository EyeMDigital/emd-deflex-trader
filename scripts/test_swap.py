import sys
from services.wallets import get_funding_wallet
from services.constants import USDC_ID
from services.algorand import is_asset_opted_in, opt_in_asset
from services import deflex as deflex_api


def main():
    addr, mnem = get_funding_wallet()
    from_asa = 0          # ALGO
    to_asa = USDC_ID      # USDC
    amount_algo = 5.0
    amount_micro = int(amount_algo * 1_000_000)

    # Ensure USDC opt-in
    if not is_asset_opted_in(addr, to_asa):
        print("Opting in to USDC…")
        txid = opt_in_asset(addr, mnem, to_asa)
        print(f"Opt-in txid: {txid}")

    print(f"Fetching Deflex quote: {amount_algo} ALGO -> USDC …")
    quote = deflex_api.fetch_quote(
        from_asa=from_asa,
        to_asa=to_asa,
        amount=amount_micro,
        quote_type="fixed-input",
        address=addr,
    )
    print("Quoted micro-USDC:", quote.get("quote"))
    print("Price impact:", quote.get("userPriceImpact"))
    print("Required app opt-ins:", quote.get("requiredAppOptIns"))

    print("Fetching executable transactions…")
    txns = deflex_api.fetch_swap_transactions(quote=quote, address=addr, slippage=0.5)
    if txns.get('txns'):
        first = txns['txns'][0]
        print('First txn keys:', list(first.keys()))
        print('logicSigBlob type:', type(first.get('logicSigBlob')).__name__)
        if isinstance(first.get('logicSigBlob'), dict):
            print('logicSigBlob keys:', list(first['logicSigBlob'].keys()))
        # Inspect all entries
        for i, t in enumerate(txns['txns']):
            lsb = t.get('logicSigBlob')
            if lsb not in (None, False):
                print(f"Txn {i} logicSigBlob type:", type(lsb).__name__)
                if isinstance(lsb, dict):
                    print(f"Txn {i} logicSigBlob keys:", list(lsb.keys()))
                print(f"Txn {i} has signature?", isinstance(t.get('signature'), str))

    print("Signing and sending…")
    txid = deflex_api.execute_swap_group(txns, signer_mnemonic=mnem)
    print("Swap submitted. TXID:", txid)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("ERROR:", e)
        sys.exit(1)