"""Writes a tiny random-weight llama GGUF that real llama.cpp can load.

The text it generates is noise, but grammar-constrained decoding is enforced
by llama.cpp itself, so it exercises the real in-process path end to end.
"""

import numpy as np


def write_toy_gguf(path, n_embd=64, n_layer=2, n_head=4, n_ff=128, ctx=1024):
    import gguf

    rng = np.random.default_rng(0)
    tokens = (["<unk>", "<s>", "</s>"] + [f"<0x{i:02X}>" for i in range(256)]
              + ["▁"] + [chr(c) for c in range(33, 127)])
    types = [2, 3, 3] + [6] * 256 + [1] * (1 + 94)
    vocab = len(tokens)

    w = gguf.GGUFWriter(str(path), "llama")
    w.add_name("toy-riya-test")
    w.add_context_length(ctx)
    w.add_embedding_length(n_embd)
    w.add_block_count(n_layer)
    w.add_feed_forward_length(n_ff)
    w.add_head_count(n_head)
    w.add_head_count_kv(n_head)
    w.add_layer_norm_rms_eps(1e-5)
    w.add_rope_dimension_count(n_embd // n_head)
    w.add_file_type(0)
    w.add_tokenizer_model("llama")
    w.add_token_list(tokens)
    w.add_token_scores([0.0] * vocab)
    w.add_token_types(types)
    w.add_bos_token_id(1)
    w.add_eos_token_id(2)
    w.add_unk_token_id(0)
    w.add_add_bos_token(True)
    w.add_chat_template(
        "{% for m in messages %}<{{ m['role'] }}> {{ m['content'] }}\n{% endfor %}"
        "{% if add_generation_prompt %}<assistant> {% endif %}"
    )

    def tensor(name, *shape, norm=False):
        data = np.ones(shape, np.float32) if norm else (rng.standard_normal(shape) * 0.05).astype(np.float32)
        w.add_tensor(name, data)

    tensor("token_embd.weight", vocab, n_embd)
    tensor("output_norm.weight", n_embd, norm=True)
    tensor("output.weight", vocab, n_embd)

    for i in range(n_layer):
        tensor(f"blk.{i}.attn_norm.weight", n_embd, norm=True)

        for n in "qkv":
            tensor(f"blk.{i}.attn_{n}.weight", n_embd, n_embd)

        tensor(f"blk.{i}.attn_output.weight", n_embd, n_embd)
        tensor(f"blk.{i}.ffn_norm.weight", n_embd, norm=True)
        tensor(f"blk.{i}.ffn_gate.weight", n_ff, n_embd)
        tensor(f"blk.{i}.ffn_up.weight", n_ff, n_embd)
        tensor(f"blk.{i}.ffn_down.weight", n_embd, n_ff)

    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()

    return path
