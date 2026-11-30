import { CheckCircleOutlined, MinusCircleOutlined } from "@ant-design/icons"
import { Button, Col, Input, Row, Space, Timeline } from "antd"
import { useEffect, useState } from "react"
import { validateTask } from "./taskValidation.mjs"

function App() {
    const [tasks, setTasks] = useState([])
    const [name, setName] = useState("")
    const [description, setDescription] = useState("")
    const [editingId, setEditingId] = useState(null)
    const [errors, setErrors] = useState({})
    const [serverError, setServerError] = useState("")
    const [saving, setSaving] = useState(false)

    const fetchAllTasks = async () => {
        const response = await fetch("/task/")
        if (!response.ok) throw new Error("Não foi possível carregar as tarefas.")
        setTasks(await response.json())
    }

    useEffect(() => {
        const refresh = () => fetchAllTasks().catch(() => setServerError("Não foi possível carregar as tarefas."))
        refresh()
        const interval = setInterval(refresh, 1000)
        return () => clearInterval(interval)
    }, [])

    const resetForm = () => {
        setName("")
        setDescription("")
        setEditingId(null)
        setErrors({})
        setServerError("")
    }

    const editTask = (task) => {
        setEditingId(task._id)
        setName(task.name)
        setDescription(task.description ?? "")
        setErrors({})
        setServerError("")
    }

    const saveTask = async (event) => {
        event.preventDefault()
        const validation = validateTask(name, description)
        setErrors(validation.errors)
        if (Object.keys(validation.errors).length) return

        setSaving(true)
        setServerError("")
        try {
            const payload = { name: validation.name }
            if (editingId !== null || description !== "") payload.description = description
            const response = await fetch(editingId === null ? "/task/" : `/task/${encodeURIComponent(editingId)}`, {
                method: editingId === null ? "POST" : "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            })
            if (!response.ok) throw new Error("Não foi possível salvar a tarefa. Verifique os dados e tente novamente.")
            resetForm()
            await fetchAllTasks()
        } catch (error) {
            setServerError(error.message || "Não foi possível salvar a tarefa.")
        } finally {
            setSaving(false)
        }
    }

    const timelineItems = [...tasks].reverse().map((task) => ({
        dot: task.completed ? <CheckCircleOutlined /> : <MinusCircleOutlined />,
        color: task.completed ? "green" : "blue",
        children: (
            <div>
                <span style={task.completed ? { textDecoration: "line-through", color: "green" } : undefined}>
                    {task.name} <small>({task._id})</small>
                </span>
                {task.description && <div>{task.description}</div>}
                <Button type="link" onClick={() => editTask(task)}>Editar</Button>
            </div>
        ),
    }))

    return (
        <Row style={{ marginTop: 50 }}>
            <Col span={14} offset={5}>
                <h1>Tarefas</h1>
                <form onSubmit={saveTask} noValidate>
                    <h2>{editingId === null ? "Criar tarefa" : "Editar tarefa"}</h2>
                    <label htmlFor="task-name">Título</label>
                    <Input id="task-name" value={name} onChange={(event) => setName(event.target.value)} aria-invalid={Boolean(errors.name)} aria-describedby={errors.name ? "name-error" : undefined} />
                    {errors.name && <div id="name-error" role="alert">{errors.name}</div>}
                    <label htmlFor="task-description">Descrição (opcional)</label>
                    <Input.TextArea id="task-description" value={description} onChange={(event) => setDescription(event.target.value)} aria-invalid={Boolean(errors.description)} aria-describedby={errors.description ? "description-error" : undefined} />
                    {errors.description && <div id="description-error" role="alert">{errors.description}</div>}
                    {serverError && <div role="alert">{serverError}</div>}
                    <Space style={{ margin: "16px 0" }}>
                        <Button type="primary" htmlType="submit" loading={saving}>Salvar</Button>
                        {editingId !== null && <Button onClick={resetForm} disabled={saving}>Cancelar</Button>}
                    </Space>
                </form>
                <Timeline mode="alternate" items={timelineItems} />
            </Col>
        </Row>
    )
}

export default App
