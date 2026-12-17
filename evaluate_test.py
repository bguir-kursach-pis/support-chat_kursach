from evaluate import main
from validate_data import profile


if __name__ == "__main__":
    print(profile()["test"])
    main("holdout")
