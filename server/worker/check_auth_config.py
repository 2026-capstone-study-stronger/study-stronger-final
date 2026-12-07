"""Print readiness without displaying tokens, secrets, or app keys."""
import json
from auth_verifier import provider_readiness

if __name__ == '__main__':
    print(json.dumps(provider_readiness(), ensure_ascii=False, indent=2))
