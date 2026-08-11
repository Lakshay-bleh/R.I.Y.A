# RIYA Tools

The Tools system is one of the most important parts of RIYA.

It gives RIYA a way to understand what it can do, find the right
capability, run it safely, and handle the result.

In simple terms:

> A tool is something RIYA knows how to do.

That could eventually mean things like:

- reading a file
- launching an application
- searching packages
- running a command
- interacting with the operating system
- talking to another service
- performing an AI action

The goal of this package is to provide the infrastructure behind
those capabilities.

How it fits together

The basic flow looks like this:

                    RIYA
                      │
                      ▼
                 ToolAPI
                      │
                      ▼
                ToolRegistry
                      │
              ┌───────┴───────┐
              │               │
              ▼               ▼
           Discover         Find
              │               │
              └───────┬───────┘
                      ▼
                 ToolExecutor
                      │
          ┌───────────┼───────────┐
          │           │           │
          ▼           ▼           ▼
       Safety      Middleware   Lifecycle
          │           │           │
          └───────────┼───────────┘
                      ▼
                    Tool
                      │
                      ▼
                 ToolResult

This separation is intentional.

RIYA should not need to know the implementation details of every
individual tool. It should be able to treat tools as capabilities.

What is a Tool?

A tool represents one action RIYA can perform.

For example:

filesystem.read
package.install
application.launch
system.info

A tool normally has information describing:

its name
what it does
its arguments
its schema
its metadata
whether it is enabled
how it should be executed

The actual implementation can be completely different from another
tool.

The framework gives them a common interface.

Tool Registry

ToolRegistry is where tools are registered.

Think of it as RIYA's toolbox.

ToolRegistry
│
├── filesystem.read
├── filesystem.write
├── application.launch
├── package.install
└── system.info

The registry is responsible for keeping track of available tools and
making them discoverable.

Tool API

ToolAPI provides a higher-level interface for working with tools.
This separation is intentional.

RIYA should not need to know the implementation details of every
individual tool. It should be able to treat tools as capabilities.

What is a Tool?

A tool represents one action RIYA can perform.

For example:

filesystem.read
package.install
application.launch
system.info

A tool normally has information describing:

its name
what it does
its arguments
its schema
its metadata
whether it is enabled
how it should be executed

The actual implementation can be completely different from another
tool.

The framework gives them a common interface.

Tool Registry

ToolRegistry is where tools are registered.

Think of it as RIYA's toolbox.

ToolRegistry
│
├── filesystem.read
├── filesystem.write
├── application.launch
├── package.install
└── system.info

The registry is responsible for keeping track of available tools and
making them discoverable.

Tool API

ToolAPI provides a higher-level interface for working with tools.

It can be used to:

register tools
register groups of tools
find tools
inspect available tools
execute tools
work with tool results

This is the layer that other parts of RIYA should generally interact
with instead of directly manipulating internal registry structures.

Tool Arguments

Tools can receive arguments.

RIYA supports both positional and keyword arguments.

For example:

executor.execute(
    "example.tool",
    "hello",
    count=3,
)

The framework also contains explicit argument representations through:

ToolArgument
ToolArguments

Arguments are kept separate from the tool itself so that the framework
can validate and reason about them.

Tool Schemas

A schema describes what a tool expects.

For example, a hypothetical tool might expect:

name:
    string
    required

force:
    boolean
    optional

Schemas become particularly important when RIYA starts making tool
decisions automatically.

An AI system should be able to look at a tool and understand:

"This tool accepts these inputs and performs this kind of action."

Tool Results

Tools should not force callers to deal with arbitrary exceptions.

RIYA uses ToolResult to represent the outcome of execution.

A successful operation can look conceptually like:

success = True
tool   = "example.tool"
value  = ...

A failed operation can look like:

success = False
tool    = "example.tool"
error   = "..."

This makes tool execution predictable.

Instead of every caller having to write its own exception handling,
the execution layer turns failures into structured results.

Tool Executor

ToolExecutor is responsible for actually running tools.

Its job includes things such as:

finding the requested tool
checking whether it is enabled
checking execution limits
applying safety checks
executing the tool
handling exceptions
handling timeouts
producing ToolResult objects

Conceptually:

Request
   │
   ▼
Find Tool
   │
   ▼
Is it enabled?
   │
   ▼
Safety Check
   │
   ▼
Execution Limits
   │
   ▼
Run Tool
   │
   ▼
Handle Result
   │
   ▼
ToolResult

This gives RIYA one controlled execution path instead of allowing
different parts of the system to execute tools however they want.

Tool Chaining

Sometimes one operation depends on the result of another.

For example:

Find application
       ↓
Get application path
       ↓
Launch application

Tool chaining allows these operations to be connected.

The output of one operation can become the input for another.

Tool Pipelines

A pipeline is a larger sequence of operations.

For example:

Input
  ↓
Tool A
  ↓
Tool B
  ↓
Tool C
  ↓
Final Result

Pipelines are useful when RIYA needs to perform a predictable,
multi-step operation.

The important thing is that individual results are preserved so that
RIYA can determine where something went wrong.

Parallel Execution

Not every tool operation needs to wait for another.

Independent operations can be executed in parallel.

For example:

             ┌── Check CPU
             │
Request ─────┼── Check RAM
             │
             └── Check Disk

Once all operations finish, their results can be collected.

This is useful for operations where waiting for each task sequentially
would be unnecessary.

Middleware

Middleware sits around tool execution.

It gives RIYA a place to implement behavior that should apply to many
tools rather than being duplicated inside every tool.

Examples include:

logging
auditing
metrics
policy enforcement
request processing
result processing

Conceptually:

Request
   ↓
Middleware
   ↓
Executor
   ↓
Tool
   ↓
Middleware
   ↓
Result
Lifecycle and Hooks

Tools have an execution lifecycle.

The framework can observe stages such as:

Before execution
       ↓
Execution
       ↓
After execution
       ↓
Success / Failure

Hooks are useful for things such as:

logging
metrics
auditing
cleanup
monitoring

They allow the framework to observe what is happening without forcing
every tool to implement the same behavior.

Dependency Injection

Some tools will eventually need services provided by RIYA.

Instead of constructing those services inside every tool, dependencies
can be injected.

For example:

RIYA Services
      │
      ▼
Dependency Container
      │
      ▼
     Tool

This makes tools easier to test and keeps them independent from
specific implementations.

Safety

Tools can eventually become extremely powerful.

A tool might be able to:

modify files
launch applications
execute commands
access networks
change system settings

Because of that, tool execution should always be treated as a
controlled operation.

The framework provides infrastructure for things such as:

safety checks
disabled tools
execution limits
timeouts
exception handling
argument validation
controlled parallel execution

The important principle is:

Being registered as a tool does not automatically make an operation
safe.

Testing

The Tools package is heavily tested.

Run the complete test suite with:

pytest -q

Or run only tool-related tests:

pytest -q tests/tools

When adding a new tool capability, tests should cover both the normal
path and failure cases.

For example:

valid input
invalid input
missing tool
disabled tool
tool exception
safety denial
timeout
execution limit
Design Philosophy

The Tools package is intentionally separated into multiple pieces.

A tool should not have to know about:

the registry
the CLI
the AI model
the pipeline system
middleware
lifecycle management
the dependency container

Those concerns belong to the framework around it.

This makes it possible to grow RIYA without turning every tool into a
giant piece of tightly coupled code.
It can be used to:

register tools
register groups of tools
find tools
inspect available tools
execute tools
work with tool results

This is the layer that other parts of RIYA should generally interact
with instead of directly manipulating internal registry structures.

Tool Arguments

Tools can receive arguments.

RIYA supports both positional and keyword arguments.

For example:

executor.execute(
    "example.tool",
    "hello",
    count=3,
)

The framework also contains explicit argument representations through:

ToolArgument
ToolArguments

Arguments are kept separate from the tool itself so that the framework
can validate and reason about them.

Tool Schemas

A schema describes what a tool expects.

For example, a hypothetical tool might expect:

name:
    string
    required

force:
    boolean
    optional

Schemas become particularly important when RIYA starts making tool
decisions automatically.

An AI system should be able to look at a tool and understand:

"This tool accepts these inputs and performs this kind of action."

Tool Results

Tools should not force callers to deal with arbitrary exceptions.

RIYA uses ToolResult to represent the outcome of execution.

A successful operation can look conceptually like:

success = True
tool   = "example.tool"
value  = ...

A failed operation can look like:

success = False
tool    = "example.tool"
error   = "..."

This makes tool execution predictable.

Instead of every caller having to write its own exception handling,
the execution layer turns failures into structured results.

Tool Executor

ToolExecutor is responsible for actually running tools.

Its job includes things such as:

finding the requested tool
checking whether it is enabled
checking execution limits
applying safety checks
executing the tool
handling exceptions
handling timeouts
producing ToolResult objects

Conceptually:

Request
   │
   ▼
Find Tool
   │
   ▼
Is it enabled?
   │
   ▼
Safety Check
   │
   ▼
Execution Limits
   │
   ▼
Run Tool
   │
   ▼
Handle Result
   │
   ▼
ToolResult

This gives RIYA one controlled execution path instead of allowing
different parts of the system to execute tools however they want.

Tool Chaining

Sometimes one operation depends on the result of another.

For example:

Find application
       ↓
Get application path
       ↓
Launch application

Tool chaining allows these operations to be connected.

The output of one operation can become the input for another.

Tool Pipelines

A pipeline is a larger sequence of operations.

For example:

Input
  ↓
Tool A
  ↓
Tool B
  ↓
Tool C
  ↓
Final Result

Pipelines are useful when RIYA needs to perform a predictable,
multi-step operation.

The important thing is that individual results are preserved so that
RIYA can determine where something went wrong.

Parallel Execution

Not every tool operation needs to wait for another.

Independent operations can be executed in parallel.

For example:

             ┌── Check CPU
             │
Request ─────┼── Check RAM
             │
             └── Check Disk

Once all operations finish, their results can be collected.

This is useful for operations where waiting for each task sequentially
would be unnecessary.

Middleware

Middleware sits around tool execution.

It gives RIYA a place to implement behavior that should apply to many
tools rather than being duplicated inside every tool.

Examples include:

logging
auditing
metrics
policy enforcement
request processing
result processing

Conceptually:

Request
   ↓
Middleware
   ↓
Executor
   ↓
Tool
   ↓
Middleware
   ↓
Result
Lifecycle and Hooks

Tools have an execution lifecycle.

The framework can observe stages such as:

Before execution
       ↓
Execution
       ↓
After execution
       ↓
Success / Failure

Hooks are useful for things such as:

logging
metrics
auditing
cleanup
monitoring

They allow the framework to observe what is happening without forcing
every tool to implement the same behavior.

Dependency Injection

Some tools will eventually need services provided by RIYA.

Instead of constructing those services inside every tool, dependencies
can be injected.

For example:

RIYA Services
      │
      ▼
Dependency Container
      │
      ▼
     Tool

This makes tools easier to test and keeps them independent from
specific implementations.

Safety

Tools can eventually become extremely powerful.

A tool might be able to:

modify files
launch applications
execute commands
access networks
change system settings

Because of that, tool execution should always be treated as a
controlled operation.

The framework provides infrastructure for things such as:

safety checks
disabled tools
execution limits
timeouts
exception handling
argument validation
controlled parallel execution

The important principle is:

Being registered as a tool does not automatically make an operation
safe.

Testing

The Tools package is heavily tested.

Run the complete test suite with:

pytest -q

Or run only tool-related tests:

pytest -q tests/tools

When adding a new tool capability, tests should cover both the normal
path and failure cases.

For example:

valid input
invalid input
missing tool
disabled tool
tool exception
safety denial
timeout
execution limit
Design Philosophy

The Tools package is intentionally separated into multiple pieces.

A tool should not have to know about:

the registry
the CLI
the AI model
the pipeline system
middleware
lifecycle management
the dependency container

Those concerns belong to the framework around it.

This makes it possible to grow RIYA without turning every tool into a
giant piece of tightly coupled code.