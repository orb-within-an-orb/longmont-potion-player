// swift-tools-version:6.0
import PackageDescription

let package = Package(
    name: "parakeet-coreml-cli",
    platforms: [
        .macOS(.v14),
    ],
    products: [
        .executable(name: "parakeet-coreml-cli", targets: ["parakeet-coreml-cli"]),
    ],
    dependencies: [
        .package(
            url: "https://github.com/FluidInference/FluidAudio.git",
            revision: "80fec6feef7237928476704259f2db54c1893138"
        ),
    ],
    targets: [
        .executableTarget(
            name: "parakeet-coreml-cli",
            dependencies: [
                .product(name: "FluidAudio", package: "FluidAudio"),
            ],
            path: "Sources/parakeet-coreml-cli"
        )
    ]
)
