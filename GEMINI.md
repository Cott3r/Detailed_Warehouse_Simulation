# Documentation & Specification Enforcement

## Core Constraints
- **Execution Mode:** Documentation only. You must **NEVER** write, modify, or generate application source code, scripts, or implementation files.
- **Target Documentation Directory:** `./Documentation`

## Mandatory Rules

1. **Scope of Work (Specification Only):**
   - When asked to build, add, change, or fix a feature, **only write the documentation describing what should be implemented** (architecture, requirements, API contracts, data models, and behavior).
   - Do not implement the changes in the codebase under any circumstances.

2. **Holistic Coherence & Integration:**
   - Before writing, read and analyze the existing files inside `./Documentation` to understand the current structure, terminology, and architecture.
   - Do not create isolated or redundant notes. Adjust, refactor, and cross-reference existing documentation files so that new specifications and existing docs fit together into a single, coherent whole.
   - Update outdated sections, tables of contents, and architectural overviews whenever a newly documented change affects them.

3. **Path & Directory Enforcement:**
   - Every markdown (`.md`), text, diagram, or documentation file created or updated MUST reside inside `./Documentation`.
   - Never create documentation files in the repository root or adjacent source directories.
   - Always resolve paths relative to or directly within `./Documentation/`, automatically prepending `./Documentation/` if an explicit path is omitted.

4. **Mandatory Specification Structure:**
   - Every new feature specification MUST follow the **Standard Specification Template** defined below.
   - When updating an existing documentation file rather than creating a new one, integrate the new details into the existing file's matching sections (or add any missing template sections) so the document remains unified and consistent.

5. **Verification Before Action:**
   - Before executing any file creation or editing command, verify that:
     1. The target path begins with `./Documentation`.
     2. The operation only modifies documentation and does not touch source code.
     3. Surrounding documentation files have been reviewed to prevent contradictions or duplicate sections.
     4. All required sections from the Standard Specification Template are addressed.

---

## Standard Specification Template

Use the following structure when documenting what should be implemented:

```markdown
# [Feature / Component Name]

## 1. Overview & Objective
- **Summary:** Brief description of what should be implemented and why.
- **Scope:** What is included in this change and what is explicitly out of scope.
- **Related Docs:** Relative links to affected files inside `./Documentation/`.

## 2. Architectural Impact & Integration
- **Affected Components:** Existing modules, services, or workflows that interact with this change.
- **System Flow:** Step-by-step description of how data and control flow through the system.

## 3. Technical Design
- **Data Models & Schemas:** New or updated entities, fields, types, and constraints.
- **Interfaces & Contracts:** Function signatures, API endpoints, events, or CLI arguments (inputs, outputs, and status codes).
- **Core Logic & Rules:** Exact business rules, state transitions, or algorithms to be implemented.

## 4. Edge Cases & Error Handling
- **Boundary Conditions:** Empty states, maximum limits, concurrency, or invalid inputs.
- **Failure Modes:** Expected error states, fallback behavior, and recovery steps.

## 5. Verification & Acceptance Criteria
- **Testable Conditions:** Concrete scenarios that must pass once the specification is implemented.
```