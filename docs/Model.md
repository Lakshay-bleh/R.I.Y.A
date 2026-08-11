Understanding the whole Model Concept

- Model : Represent one AI model
- ModelConfig : Stores configuation and setting of the model
- ModelRegistry : Knows which model exists
- ModelManager : Controls loading, unloading and switching of the model
- ModelBackend : Talks to the interface engine

Config -> Model -> Registry -> Manager -> Backend

### Model : What is this model?
name
version
path
format
backend
context_length
capabilities

### ModelConfig : How should this run?
temperature
max_tokens
context_length
top_p
streaming

### ModelRegistry : Which model does Riya Know about?
register(model)
unregister(name)
get(name)
list()
exists(name)

### ModelManager: Which model is actually running rn?
load()
unload()
switch()
current()
status()

basically lifecycle of model

### ModelBackend: How does Riya actually run a model? 
llama, maybe another backend, future backend, etc

-------------------------------------------------------------

# LIFECYCLE

Establish the model states:
NOT_LOADED -> LOADIG -> LOADED -> UNLOADING -> NOT_LOADED

-------------------------------------------------------------