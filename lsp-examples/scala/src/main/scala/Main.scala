class Greeter(name: String) {
  def greet: String = s"hello $name"
}

object Main {
  def add(a: Int, b: Int): Int = a + b

  def main(args: Array[String]): Unit = {
    println(new Greeter("lsp").greet + " " + add(1, 2))
  }
}
