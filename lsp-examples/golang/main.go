package main

import "fmt"

type Greeter struct {
	Name string
}

func (g Greeter) Greet() string {
	return "hello " + g.Name
}

func Add(a, b int) int {
	return a + b
}

func main() {
	fmt.Println(Greeter{Name: "lsp"}.Greet(), Add(1, 2))
}
