# Changelog

All notable changes to FRACKTAL will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-28

### Added
- SQLite WAL memory store (`fracktal/store.py`) with atomic writes, crash
  recovery, multi-process concurrency and one-file backup.
- Lossless zlib content storage with SHA-256 verification on every read.
- Deterministic SHA-256 symbolic fingerprints (`fracktal/codec.py`) that are
  stable across processes.
- SQLite FTS5 BM25 search fused with symbolic similarity.
- Project-scoped memory with shared and private (`agent_id`) visibility.
- Decision tracking with status and supersede chains.
- Checkpoints with plan, structured state and parent links; restore and
  rollback tools.
- Token-bounded selective context: `build_context`.
- MCP server on MCP Python SDK 2.x (protocol 2026-07-28) with stdio and
  Streamable HTTP transports, server instructions and resources.
- Optional AIWG adapter: import `.aiwg/` artifacts, report status, export a
  working-set snapshot to `.aiwg/fracktal/`.
- CLI commands: `migrate`, `doctor`, `aiwg import|status|export`.
- Validation harness `benchmarks/validation.py` and reports.
- Install guide, Windows/Linux MCP config examples.

### Fixed
- MCP server failed to import on current MCP SDK (`mcp.server.fastmcp`
  removed in SDK 2.x).
- Symbol IDs depended on `PYTHONHASHSEED` and changed on every start.
- Concurrent writers lost records when updating `index.json`.
- `fracktal analyze` crashed on a missing `structural_entropy` key.
- Import-time warning printed to stdout, which can break stdio MCP framing.
- `mcp_server` was not packaged and had no entry point.

### Changed
- New default store is `~/.fracktal/memory.db` (override with `FRACKTAL_DB`).
- The original JSON store, original server and original tests are kept
  unchanged for comparison.
- Version 2.0.0; requirements pin `mcp>=2.0.0,<3.0.0`.

## [1.0.0] - 2024-08-01

### Added
- **Recursive Pattern Compression**: Novel algorithm for compressing symbolic sequences
- **Perfect Reconstruction**: Bit-perfect data recovery with semantic understanding
- **CLI Interface**: Command-line tools for compression, decompression, and analysis
- **Advanced Pattern Detection**: Intelligent pattern recognition with space-saving optimization
- **Comprehensive Testing**: Unit tests, stress tests, and performance benchmarks
- **Scientific Documentation**: Research-grade documentation and theoretical foundations

### Changed
- **Package Rename**: Renamed from FRSOE to FRACKTAL for better branding
- **Enhanced Compression**: Improved from 1.00x to 2.83x average compression ratio
- **Performance Optimization**: Faster processing with reduced memory overhead
- **Professional Documentation**: Scientific tone with subtle competitive positioning

### Technical Improvements
- **Pattern Selection**: Smart algorithm that only uses patterns that save significant space
- **Memory Efficiency**: Limited pattern dictionary to prevent overhead
- **Scalability**: Linear time complexity with reasonable pattern length limits
- **Error Handling**: Robust error handling and validation

### Performance Characteristics
- **Highly Repetitive Data**: 6.28x compression ratio
- **Structured Data**: 2.46x compression ratio  
- **Mixed Content**: 1.17-1.43x compression ratio
- **Compression Speed**: 0.003-0.085s for typical datasets
- **Reconstruction Speed**: 0.001-0.003s

### Research Applications
- **Semantic Data Deduplication**: Identify structurally similar data
- **Version Control**: Track structural changes in data
- **AI/ML Preprocessing**: Compress training data while preserving meaning
- **Blockchain Optimization**: Efficient on-chain data storage
- **Knowledge Graph Compression**: Compress semantic networks

## [0.9.0] - 2024-07-31

### Added
- **Core FRSOE Implementation**: Recursive Symbolic Ontology engine
- **Symbolic Extraction**: Convert data to symbolic representations
- **Fractal Hash Collapse**: Recursive hashing for compact representation
- **Entropy Preservation**: Maintain structural entropy across transformations
- **Perfect Reconstruction**: Bit-perfect data recovery
- **Basic Testing**: Unit tests and basic functionality verification

### Technical Foundation
- **RSO Tree Construction**: Hierarchical symbolic representation
- **Codex Generation**: Mapping between original data and symbols
- **Semantic Fingerprinting**: Unique identifiers for data structures
- **Universal Applicability**: Works with any structured data format

### Limitations
- **No Actual Compression**: 1.00x compression ratio (symbolic representation only)
- **Research Focus**: Primarily a research prototype
- **Limited Documentation**: Basic documentation and examples

---

## Future Roadmap

### Planned Features
- **Advanced Pattern Recognition**: Machine learning-based pattern detection
- **Domain-Specific Optimizations**: Specialized compression for specific data types
- **Parallel Processing**: Multi-threading for large datasets
- **Streaming Support**: Real-time compression and decompression
- **Integration APIs**: Easy integration with existing systems

### Research Directions
- **Neural Integration**: Combine with neural compression methods
- **Quantum Optimization**: Explore quantum computing applications
- **Cross-Domain Transfer**: Apply patterns learned from one domain to another
- **Semantic Similarity**: Advanced similarity detection algorithms

### Performance Goals
- **Higher Compression Ratios**: Target 10x+ compression for structured data
- **Faster Processing**: Sub-millisecond compression for small datasets
- **Lower Memory Usage**: Optimize for memory-constrained environments
- **Better Scalability**: Handle datasets of any size efficiently 