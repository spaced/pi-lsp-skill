from dataclasses import dataclass


@dataclass
class Greeter:
    name: str

    def greet(self) -> str:
        return f"hello {self.name}"


def add(a: int, b: int) -> int:
    return a + b


if __name__ == "__main__":
    print(Greeter("lsp").greet(), add(1, 2))
