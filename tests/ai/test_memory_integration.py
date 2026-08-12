from riya.ai.memory_integration import MemoryIntegration


def test_memory_integration_remember_and_recall():
    memory = MemoryIntegration()

    memory.clear()
    memory.remember("RIYA is smart", importance=1)
    results = memory.recall("RIYA")

    assert isinstance(results, list)
    assert any("RIYA" in str(value) for value in results)
