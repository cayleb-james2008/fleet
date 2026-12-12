import json


def load():
    with open("config.json") as handle:
        config = json.load(handle)
    return config["host"], int(config["prot"])


if __name__ == "__main__":
    print(load())
