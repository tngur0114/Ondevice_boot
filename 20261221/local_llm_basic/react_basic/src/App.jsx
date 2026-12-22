import Header from "./components/Header"
import Greeting from "./components/Greeting"
import Counter from "./components/Counter"
function App() {
  let name = "joy"
  return (
    <>
      <Header />
      <Greeting name = "joy" age = "25" />
      <Counter />
    </>
  )
}

export default App
