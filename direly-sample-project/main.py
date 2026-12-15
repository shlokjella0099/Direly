import json
import os

data = json.loads(os.environ["DIRELY_INPUT"])

print(json.dumps({
    "response": data["message"]
}))
