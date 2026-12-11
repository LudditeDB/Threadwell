// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "meetingkit",
    platforms: [.macOS(.v14)],
    dependencies: [
        // Local on-device speech models for Apple silicon (Apache-2.0).
        .package(url: "https://github.com/FluidInference/FluidAudio.git", from: "0.17.0")
    ],
    targets: [
        .executableTarget(
            name: "meetingkit",
            dependencies: [.product(name: "FluidAudio", package: "FluidAudio")],
            swiftSettings: [.swiftLanguageMode(.v5)]
        )
    ]
)
