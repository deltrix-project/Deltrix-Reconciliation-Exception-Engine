// Drop into src/ of a Vite React app (npm create vite@latest frontend -- --template react; npm i axios)
import { useState } from 'react'
import axios from 'axios'

export default function Upload() {
  const [result, setResult] = useState(null)
  const send = async (e) => {
    const form = new FormData()
    form.append('file', e.target.files[0])
    const { data } = await axios.post('http://localhost:8080/api/imports', form)
    setResult(data)
  }
  return (<div><input type="file" accept=".csv" onChange={send} /><pre>{JSON.stringify(result, null, 2)}</pre></div>)
}
