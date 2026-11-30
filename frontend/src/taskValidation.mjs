// Match Python's str.strip() and len() (Unicode code points), not UTF-16 units.
const outerWhitespace = /^[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+|[\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+$/gu

export function validateTask(name, description) {
    const trimmedName = name.replace(outerWhitespace, "")
    const errors = {}
    const nameLength = Array.from(trimmedName).length
    if (nameLength < 3 || nameLength > 100) {
        errors.name = "O título deve ter entre 3 e 100 caracteres após remover espaços externos."
    }
    if (Array.from(description).length > 500) {
        errors.description = "A descrição deve ter no máximo 500 caracteres."
    }
    return { name: trimmedName, errors }
}
