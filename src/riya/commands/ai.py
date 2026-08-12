from riya.ai.resources import cpu_percent, memory_usage, gpu_utilization
from riya.ai.api import get_manager, get_storage
from riya.ai.metrics import DEFAULT_METRICS


def ai_command(args):
    if args and len(args) != 1:
        print("Usage: ai stats")
        return

    if args and args[0].lower() != "stats":
        print("Usage: ai stats")
        return

    manager = get_manager()
    storage = get_storage()

    loaded = manager.active_model

    print("AI Status")
    print("---------")
    print(f"Model loaded: {loaded.name if loaded else 'none'}")
    print(f"Backend: {loaded.backend if loaded else 'none'}")
    print(f"Context length: {loaded.context_length if loaded else 'n/a'}")

    print()
    print("Resources")
    print("---------")
    print(f"CPU usage: {cpu_percent():.1f}%")

    mem = memory_usage()
    print(f"Memory: {mem['used']:.1f} MiB / {mem['total']:.1f} MiB ({mem['percent']:.1f}%)")

    gpu = gpu_utilization()
    if gpu:
        print(f"GPUs: {gpu['count']}")
        for index, gpu_info in enumerate(gpu['gpus'], start=1):
            print(f"  GPU {index}: {gpu_info['name']} {gpu_info['memory_mb']} MiB {gpu_info['util_percent']}%")
    else:
        print("GPUs: none")

    print()
    print("Model storage")
    print("--------------")
    print(f"Stored models: {len(storage.list_models())}")

    print()
    print("Performance")
    print("-----------")

    load_times = DEFAULT_METRICS.get_timings("model_load")
    if load_times:
        print(f"Last model load time: {load_times[-1]:.2f}s")
    else:
        print("Last model load time: n/a")

    prompt_tokens = DEFAULT_METRICS.get_counter("prompt_tokens")
    generated_tokens = DEFAULT_METRICS.get_counter("generated_tokens")
    print(f"Prompt tokens: {prompt_tokens}")
    print(f"Generated tokens: {generated_tokens}")

    inference_times = DEFAULT_METRICS.get_timings("inference")
    if inference_times:
        total_time = sum(inference_times)
        tokens_per_sec = generated_tokens / total_time if total_time > 0 else 0.0
        print(f"Inference latency (last): {inference_times[-1]:.2f}s")
        print(f"Tokens/sec: {tokens_per_sec:.2f}")
    else:
        print("Inference latency (last): n/a")
        print("Tokens/sec: n/a")
