interface Greeter {
  name: string;
}

class GreeterImpl implements Greeter {
  constructor(public name: string) {}

  greet(): string {
    return `hello ${this.name}`;
  }
}

export function add(a: number, b: number): number {
  return a + b;
}

const g: GreeterImpl = new GreeterImpl("lsp");
console.log(g.greet(), add(1, 2));
