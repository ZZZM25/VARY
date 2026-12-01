// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

/// @title VARYRegistry
/// @notice Append-only registry of the digests that a data owner publishes for VARY.
///         One entry per data version: (version, n, rootS, rootT, paramsHash, timestamp).
contract VARYRegistry {
    struct Entry {
        uint64 n;            // number of trajectories covered by this version
        uint64 timestamp;    // block timestamp of the publication
        bytes32 rootS;       // root digest of the RA-tree
        bytes32 rootT;       // root digest of the TA-tree
        bytes32 paramsHash;  // digest of the public parameters (network version, theta, K, beta, bucket bounds)
    }

    address public immutable owner;
    mapping(bytes32 => Entry[]) private history;  // dataset id => versions (index = version - 1)

    event Published(bytes32 indexed dataset, uint256 indexed version, uint64 n,
                    bytes32 rootS, bytes32 rootT, bytes32 paramsHash);

    constructor() {
        owner = msg.sender;
    }

    function publish(bytes32 dataset, uint64 n, bytes32 rootS, bytes32 rootT, bytes32 paramsHash)
        external returns (uint256 version)
    {
        require(msg.sender == owner, "only the data owner can publish");
        Entry[] storage h = history[dataset];
        if (h.length > 0) {
            require(n >= h[h.length - 1].n, "versions are append-only");
        }
        h.push(Entry(n, uint64(block.timestamp), rootS, rootT, paramsHash));
        version = h.length;
        emit Published(dataset, version, n, rootS, rootT, paramsHash);
    }

    function versionCount(bytes32 dataset) external view returns (uint256) {
        return history[dataset].length;
    }

    function getVersion(bytes32 dataset, uint256 version) public view returns (Entry memory) {
        require(version >= 1 && version <= history[dataset].length, "no such version");
        return history[dataset][version - 1];
    }

    function latest(bytes32 dataset) external view returns (uint256 version, Entry memory entry) {
        version = history[dataset].length;
        require(version > 0, "nothing published");
        entry = history[dataset][version - 1];
    }
}
