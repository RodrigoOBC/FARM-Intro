import { CheckCircleOutlined, MinusCircleOutlined } from "@ant-design/icons"
import { Button, Checkbox, Col, Input, Row, Select, Space, Tag, Timeline } from "antd"
import { useEffect, useState } from "react"
import { validateTask } from "./taskValidation.mjs"

async function apiError(response, fallback) {
    try {
        const payload = await response.json()
        return {
            message: payload.message || fallback,
            details: payload.details || [],
        }
    } catch {
        return { message: fallback, details: [] }
    }
}

function App() {
    const [tasks, setTasks] = useState([])
    const [name, setName] = useState("")
    const [description, setDescription] = useState("")
    const [status, setStatus] = useState("pending")
    const [priority, setPriority] = useState("medium")
    const [tags, setTags] = useState("")
    const [dueDate, setDueDate] = useState("")
    const [filters, setFilters] = useState({ status: "", priority: "", tag: "", search: "", overdue: false })
    const [page, setPage] = useState(1)
    const [limit, setLimit] = useState(10)
    const [sortBy, setSortBy] = useState("created_at")
    const [sortOrder, setSortOrder] = useState("desc")
    const [pagination, setPagination] = useState(null)
    const [editingId, setEditingId] = useState(null)
    const [errors, setErrors] = useState({})
    const [serverError, setServerError] = useState("")
    const [saving, setSaving] = useState(false)

    const fetchAllTasks = async (activeFilters = filters, activePage = page) => {
        const params = new URLSearchParams()
        Object.entries(activeFilters).forEach(([key, value]) => {
            if (value !== "" && value !== false) params.set(key, String(value))
        })
        params.set("page", String(activePage))
        params.set("limit", String(limit))
        params.set("sort_by", sortBy)
        params.set("sort_order", sortOrder)
        const response = await fetch(`/task/${params.toString() ? `?${params}` : ""}`)
        if (!response.ok) {
            const failure = await apiError(response, "Não foi possível carregar as tarefas.")
            throw new Error(failure.message)
        }
        const data = await response.json()
        setTasks(data.items)
        setPagination(data.pagination)
    }

    useEffect(() => {
        const refresh = () => fetchAllTasks(filters, page).catch(() => setServerError("Não foi possível carregar as tarefas."))
        refresh()
        const interval = setInterval(refresh, 1000)
        return () => clearInterval(interval)
    }, [filters, page, limit, sortBy, sortOrder])

    const resetForm = () => {
        setName("")
        setDescription("")
        setStatus("pending")
        setPriority("medium")
        setTags("")
        setDueDate("")
        setEditingId(null)
        setErrors({})
        setServerError("")
    }

    const editTask = (task) => {
        setEditingId(task._id)
        setName(task.name)
        setDescription(task.description ?? "")
        setStatus(task.status ?? "pending")
        setPriority(task.priority ?? "medium")
        setTags((task.tags ?? []).join(", "))
        setDueDate(task.due_date ?? "")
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
            const payload = {
                name: validation.name,
                status,
                priority,
                tags: tags.split(",").map((tag) => tag.trim()).filter(Boolean),
            }
            if (dueDate) payload.due_date = dueDate
            if (editingId !== null || description !== "") payload.description = description
            const response = await fetch(editingId === null ? "/task/" : `/task/${encodeURIComponent(editingId)}`, {
                method: editingId === null ? "POST" : "PUT",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            })
            if (!response.ok) {
                const failure = await apiError(response, "Não foi possível salvar a tarefa.")
                const serverErrors = Object.fromEntries(
                    failure.details.filter((detail) => detail.field).map((detail) => [detail.field, detail.message])
                )
                setErrors(serverErrors)
                throw new Error(failure.message)
            }
            resetForm()
            await fetchAllTasks(filters, page)
        } catch (error) {
            setServerError(error.message || "Não foi possível salvar a tarefa.")
        } finally {
            setSaving(false)
        }
    }

    const changeFilter = (key, value) => {
        const nextFilters = { ...filters, [key]: value }
        setFilters(nextFilters)
        setPage(1)
        fetchAllTasks(nextFilters, 1).catch(() => setServerError("Não foi possível carregar as tarefas."))
    }

    const clearFilters = () => {
        const cleared = { status: "", priority: "", tag: "", search: "", overdue: false }
        setFilters(cleared)
        setPage(1)
        fetchAllTasks(cleared, 1).catch(() => setServerError("Não foi possível carregar as tarefas."))
    }

    const changeOrdering = (key, value) => {
        setPage(1)
        if (key === "limit") setLimit(value)
        if (key === "sort_by") setSortBy(value)
        if (key === "sort_order") setSortOrder(value)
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
                <Tag color={task.priority === "high" ? "red" : task.priority === "low" ? "blue" : "gold"}>
                    Prioridade: {task.priority ?? "medium"}
                </Tag>
                {(task.tags ?? []).map((tag) => <Tag key={tag}>{tag}</Tag>)}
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
                    <label htmlFor="task-status">Status</label>
                    <Select id="task-status" value={status} onChange={setStatus} options={[{ value: "pending", label: "Pendente" }, { value: "in_progress", label: "Em andamento" }, { value: "completed", label: "Concluída" }]} />
                    <label htmlFor="task-priority">Prioridade</label>
                    <Select id="task-priority" value={priority} onChange={setPriority} options={[{ value: "low", label: "Baixa" }, { value: "medium", label: "Média" }, { value: "high", label: "Alta" }]} />
                    <label htmlFor="task-tags">Tags, separadas por vírgula (até 5)</label>
                    <Input id="task-tags" placeholder="work, home" value={tags} onChange={(event) => setTags(event.target.value)} />
                    <label htmlFor="task-due-date">Prazo</label>
                    <Input id="task-due-date" type="date" value={dueDate} onChange={(event) => setDueDate(event.target.value)} />
                    {serverError && <div role="alert">{serverError}</div>}
                    <Space style={{ margin: "16px 0" }}>
                        <Button type="primary" htmlType="submit" loading={saving}>Salvar</Button>
                        {editingId !== null && <Button onClick={resetForm} disabled={saving}>Cancelar</Button>}
                    </Space>
                </form>
                <h2>Pesquisar e filtrar</h2>
                <Space wrap>
                    <Input placeholder="Título ou descrição" value={filters.search} onChange={(event) => changeFilter("search", event.target.value)} />
                    <Select allowClear placeholder="Status" value={filters.status || undefined} onChange={(value) => changeFilter("status", value ?? "")} options={[{ value: "pending", label: "Pendente" }, { value: "in_progress", label: "Em andamento" }, { value: "completed", label: "Concluída" }]} />
                    <Select allowClear placeholder="Prioridade" value={filters.priority || undefined} onChange={(value) => changeFilter("priority", value ?? "")} options={[{ value: "low", label: "Baixa" }, { value: "medium", label: "Média" }, { value: "high", label: "Alta" }]} />
                    <Input placeholder="Tag" value={filters.tag} onChange={(event) => changeFilter("tag", event.target.value)} />
                    <Checkbox checked={filters.overdue} onChange={(event) => changeFilter("overdue", event.target.checked)}>Atrasadas</Checkbox>
                    <Select value={sortBy} onChange={(value) => changeOrdering("sort_by", value)} options={[{ value: "created_at", label: "Criação" }, { value: "title", label: "Título" }, { value: "priority", label: "Prioridade" }, { value: "due_date", label: "Prazo" }]} />
                    <Select value={sortOrder} onChange={(value) => changeOrdering("sort_order", value)} options={[{ value: "asc", label: "Crescente" }, { value: "desc", label: "Decrescente" }]} />
                    <Select value={limit} onChange={(value) => changeOrdering("limit", value)} options={[10, 25, 50, 100].map((value) => ({ value, label: `${value} por página` }))} />
                    <Button onClick={clearFilters}>Limpar filtros</Button>
                </Space>
                {tasks.length === 0 && <p>Nenhuma tarefa encontrada.</p>}
                <Timeline mode="alternate" items={timelineItems} />
                {pagination && <Space>
                    <Button disabled={!pagination.has_previous} onClick={() => setPage((current) => current - 1)}>Anterior</Button>
                    <span>Página {pagination.page} de {pagination.total_pages || 1} ({pagination.total_items} tarefas)</span>
                    <Button disabled={!pagination.has_next} onClick={() => setPage((current) => current + 1)}>Próxima</Button>
                </Space>}
            </Col>
        </Row>
    )
}

export default App
