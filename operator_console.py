"""Run on a separate trusted terminal. Ephemeral key, no signing endpoint."""
import json
import secrets
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from approval import ACTIONS, encode, message


def sign(key, action, text):
    if action not in ACTIONS or not isinstance(text, str) or not 1 <= len(text) <= 500:
        raise ValueError("invalid action or text")
    header = int(time.time()).to_bytes(8, "big") + secrets.token_bytes(16)
    return encode(header + key.sign(message(header, action, text)))


def main():
    key = Ed25519PrivateKey.generate()
    print(key.public_key().public_bytes_raw().hex(), flush=True)
    while True:
        try:
            action = input("Action (empty to quit) > ")
            if not action:
                break
            text = input("Exact synthetic message > ")
            print(json.dumps([action, text], ensure_ascii=True))
            if input("Repeat action to approve for 120s > ") == action:
                print(sign(key, action, text), flush=True)
        except EOFError:
            break
        except ValueError:
            print("Invalid request", flush=True)


if __name__ == "__main__":
    main()
