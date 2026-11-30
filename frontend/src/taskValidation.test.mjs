import assert from "node:assert/strict"
import test from "node:test"
import { validateTask } from "./taskValidation.mjs"

test("accepts and trims title boundaries, counting Unicode code points", () => {
    for (const name of ["abc", "x".repeat(100), "  abc  ", " 😀😀😀 ", "x".repeat(100) + "  ", "\u0085abc\u0085"]) {
        const result = validateTask(name, "x".repeat(500))
        assert.deepEqual(result.errors, {})
    }
    assert.equal(validateTask("  abc  ", "").name, "abc")
})

test("rejects empty and out-of-range titles", () => {
    for (const name of ["", " \t\n ", "ab", "  ab  ", "x".repeat(101)]) {
        assert.ok(validateTask(name, "").errors.name)
    }
})

test("rejects descriptions over 500 characters", () => {
    assert.ok(validateTask("abc", "😀".repeat(501)).errors.description)
    assert.deepEqual(validateTask("abc", "😀".repeat(500)).errors, {})
})
