# Third-party notices

The [MIT license](LICENSE) applies to the project's original code. Minecraft, its assets, other software and third-party marks retain their own rights. No Minecraft client, server, modified distribution, mod loader, AI model or provider credential is bundled. Screenshots illustrate the mod running in Minecraft and do not grant rights to underlying game assets.

## Included build tooling

The source tree contains the unmodified Gradle 9.3.1 wrapper scripts and JAR, distributed under [Apache License 2.0](gradle/wrapper/LICENSE). The wrapper JAR includes its own license. The wrapper downloads Gradle separately. Check the [official distribution and wrapper hashes](https://gradle.org/release-checksums/).

## Installed separately

| Software | Terms |
| --- | --- |
| Minecraft Java Edition 26.4.1 and Mojang Authlib 13.0.85 | Treat as proprietary game components. The [Minecraft EULA](https://www.minecraft.net/eula) and [Usage Guidelines](https://www.minecraft.net/usage-guidelines) apply. No separate redistribution right is assumed. |
| [Fabric Loader 0.20.1](https://github.com/FabricMC/fabric-loader/blob/master/LICENSE) and [Fabric API 0.170.1+26.4.1](https://github.com/FabricMC/fabric-api/blob/26.4/LICENSE) | Apache-2.0. The compile classpath uses Fabric API base, lifecycle events and key mapping. |
| [Python 3.12](https://docs.python.org/3/license.html) | Python Software Foundation license and accompanying notices |
| [fastjsonschema 2.22.2](https://pypi.org/project/fastjsonschema/2.22.2/) | BSD-3-Clause |
| [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/) | MIT-CMU. Wheel components have their own notices. |
| [Eclipse Temurin JDK 25](https://adoptium.net/temurin/) | GPL-2.0 with Classpath Exception and accompanying notices |

## Compile-only libraries supplied by the game and loader

The [compiler manifest](tools/compile.json) pins downloads by hash. The public mod JAR includes no copies of these libraries.

- [SpongePowered Mixin](https://github.com/SpongePowered/Mixin) 0.17.5+mixin.0.8.7, [Brigadier](https://github.com/Mojang/brigadier/blob/master/LICENSE) 1.3.11, [DataFixerUpper](https://github.com/Mojang/DataFixerUpper/blob/master/LICENSE) 11.0.22, [JOML](https://github.com/JOML-CI/JOML/blob/main/LICENSE) 1.10.9 and [SLF4J API](https://www.slf4j.org/license.html) 2.0.20 use the MIT license.
- [Gson](https://github.com/google/gson/blob/main/LICENSE) 2.15.0 and [fastutil](https://github.com/vigna/fastutil/) 8.5.19 use Apache-2.0.

MCP clients and AI services are optional third-party products subject to their providers' terms. Obtain them directly from their publishers. This project does not distribute them.

NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.
