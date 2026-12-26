package redstoneai;

import com.google.gson.*;
import net.minecraft.core.*;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.*;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.entity.*;
import net.minecraft.world.entity.decoration.*;
import net.minecraft.world.entity.decoration.painting.Painting;
import net.minecraft.world.item.*;
import net.minecraft.world.level.block.Mirror;
import net.minecraft.world.level.block.entity.*;
import net.minecraft.world.phys.AABB;
import java.util.*;
import static redstoneai.WorldTools.*;

/** Typed decorations only. No caller-supplied entity NBT, commands or unscoped removal. */
final class WorldDecor {
    private static final String TAG="redstoneai.decoration";
    private static final List<String> PARTS=List.of("head","body","leftArm","rightArm","leftLeg","rightLeg");
    private static final Set<String> SLOTS=Set.of("head","chest","legs","feet","mainhand","offhand");

    private static String get(JsonObject o,String k,String d) { return o.has(k)?string(o,k):d; }
    private static float angle(JsonElement v) {
        require(v.isJsonPrimitive() && v.getAsJsonPrimitive().isNumber() && Math.abs(v.getAsDouble())<=360,
            "Angle outside +/-360 degrees");
        return v.getAsFloat();
    }

    private static DyeColor dye(String name) {
        DyeColor color=DyeColor.byName(name,null);
        require(color!=null,"Unknown dye color");
        return color;
    }

    private static ItemStack item(String key) {
        Identifier name=Identifier.parse(key);
        require(name.getNamespace().equals("minecraft") && !name.getPath().matches(
            ".*(spawn_egg|command_block|structure_block|jigsaw|tnt|lava_bucket|fire_charge|flint_and_steel|end_crystal|debug_stick).*"),
            "Unsafe decorative item");
        var item=BuiltInRegistries.ITEM.getOptional(name).orElseThrow(()->new IllegalArgumentException("Unknown item: "+key));
        return item==Items.AIR?ItemStack.EMPTY:new ItemStack(item);
    }

    private static JsonObject signSide(SignText text) {
        return json("lines",text.getMessages(false).stream().map(Component::getString).toList(),
            "color",text.getColor().getName(),"glow",text.hasGlowingText());
    }

    static void describe(BlockEntity be,JsonObject result) {
        if(be instanceof SignBlockEntity sign) {
            result.add("front",signSide(sign.getText(SignTextSlot.FRONT)));
            result.add("back",signSide(sign.getText(SignTextSlot.BACK)));
        } else if(be instanceof BannerBlockEntity banner) {
            JsonArray patterns=new JsonArray();
            for(var layer:banner.getPatterns().layers())
                patterns.add(json("pattern",layer.pattern().getRegisteredName(),"color",layer.color().getName()));
            result.add("patterns",patterns);
        }
    }

    static void text(ServerLevel level,BlockPos p,JsonObject args,boolean banner) {
        BlockEntity be=level.getBlockEntity(p);
        if(!banner && be instanceof SignBlockEntity sign) {
            SignTextSlot side=SignTextSlot.valueOf(get(args,"side","front").toUpperCase(Locale.ROOT));
            var lines=args.getAsJsonArray("lines");
            require(lines!=null && lines.size()<=4,"Use up to four sign lines");
            List<Component> messages=new ArrayList<>();
            for(JsonElement e:lines) {
                String line=e.getAsString();
                require(line.length()<=80 && line.chars().noneMatch(Character::isISOControl),"Use short plain text");
                messages.add(Component.literal(line));
            }
            while(messages.size()<4) messages.add(Component.empty());
            sign.setText(new SignText(List.copyOf(messages),List.copyOf(messages),
                dye(get(args,"color","black")),flag(args,"glow",false)),side);
        } else if(banner && be instanceof BannerBlockEntity flag) {
            var patterns=args.getAsJsonArray("patterns");
            require(patterns!=null && patterns.size()<=6,"Use up to six banner patterns");
            var registry=level.registryAccess().lookupOrThrow(Registries.BANNER_PATTERN);
            var layers=new BannerPatternLayers.Builder();
            for(JsonElement raw:patterns) {
                var layer=raw.getAsJsonObject();
                layers.add(registry.get(Identifier.parse(string(layer,"pattern"))).orElseThrow(
                    ()->new IllegalArgumentException("Unknown banner pattern")),dye(string(layer,"color")));
            }
            ItemStack stack=flag.getItem().copy();
            stack.set(DataComponents.BANNER_PATTERNS,layers.build());
            flag.applyComponentsFromItemStack(stack);
        } else throw new IllegalArgumentException("Wrong sign or banner target");
        be.setChanged();
        level.sendBlockUpdated(p,be.getBlockState(),be.getBlockState(),2);
    }

    private static BlockPos anchor(Entity e) {
        return e instanceof HangingEntity hanging?hanging.getPos():e.blockPosition();
    }

    private static List<Entity> managed(ServerLevel l,Box box) {
        var bounds=box.bounds();
        var entities=l.getEntities((Entity)null,AABB.encapsulatingFullBlocks(box.min(),box.max()).inflate(4),
            e->e.isAlive() && e.entityTags().contains(TAG) && bounds.isInside(anchor(e))
                && (e instanceof ItemFrame || e instanceof Painting || e instanceof ArmorStand));
        entities.sort(Comparator.comparing((Entity e)->anchor(e)).thenComparing(e->e.getDirection().getName()));
        return entities;
    }

    static int clear(ServerLevel l,Box box) {
        List<Entity> entities=managed(l,box);
        entities.forEach(Entity::discard);
        return entities.size();
    }

    private static float[] angles(Rotations r) { return new float[]{r.x(),r.y(),r.z()}; }
    private static Rotations rotation(JsonObject pose,String part,Rotations def) {
        if(!pose.has(part)) return def;
        JsonArray xyz=pose.getAsJsonArray(part);
        require(xyz.size()==3,"Pose needs [x,y,z] degrees");
        return new Rotations(angle(xyz.get(0)),angle(xyz.get(1)),angle(xyz.get(2)));
    }

    private static JsonObject describe(Entity e) {
        JsonObject row=json("pos",xyz(anchor(e)));
        if(e instanceof HangingEntity h) row.addProperty("facing",h.getDirection().getName());
        if(e instanceof Painting painting) {
            row.addProperty("kind","painting");
            row.addProperty("variant",painting.getVariant().getRegisteredName());
        } else if(e instanceof ItemFrame frame) {
            row.addProperty("kind",frame instanceof GlowItemFrame?"glow_item_frame":"item_frame");
            row.addProperty("rotation",frame.getRotation());
            row.addProperty("item",BuiltInRegistries.ITEM.getKey(frame.getItem().getItem()).toString());
        } else if(e instanceof ArmorStand stand) {
            row.addProperty("kind","armor_stand");
            row.addProperty("yaw",stand.getYRot());
            row.addProperty("arms",stand.showArms());
            row.addProperty("base",stand.showBasePlate());
            row.add("pose",json("head",angles(stand.getHeadPose()),"body",angles(stand.getBodyPose()),
                "leftArm",angles(stand.getLeftArmPose()),"rightArm",angles(stand.getRightArmPose()),
                "leftLeg",angles(stand.getLeftLegPose()),"rightLeg",angles(stand.getRightLegPose())));
            var gear=new JsonObject();
            for(String key:SLOTS) {
                var item=stand.getItemBySlot(EquipmentSlot.byName(key));
                if(!item.isEmpty()) gear.addProperty(key,BuiltInRegistries.ITEM.getKey(item.getItem()).toString());
            }
            row.add("equipment",gear);
        }
        return row;
    }

    static JsonArray list(ServerLevel l,Box box) {
        var entities=managed(l,box);
        require(entities.size()<=256,"More than 256 decorations in this region");
        var result=new JsonArray();
        for(Entity e:entities) result.add(describe(e));
        return result;
    }

    private static ArmorStand stand(ServerLevel l,BlockPos p,JsonObject row) {
        checked(p.above());
        var stand=new ArmorStand(l,p.getX()+.5,p.getY(),p.getZ()+.5);
        float yaw=row.has("yaw")?angle(row.get("yaw")):0;
        stand.snapTo(p.getX()+.5,p.getY(),p.getZ()+.5,yaw,0);
        stand.setYHeadRot(yaw);
        stand.setYBodyRot(yaw);
        stand.setNoGravity(true);
        stand.setShowArms(flag(row,"arms",true));
        stand.setNoBasePlate(!flag(row,"base",true));
        if(row.has("pose")) {
            JsonObject pose=row.getAsJsonObject("pose");
            require(PARTS.containsAll(pose.keySet()),"Unknown armor stand joint");
            stand.setHeadPose(rotation(pose,"head",stand.getHeadPose()));
            stand.setBodyPose(rotation(pose,"body",stand.getBodyPose()));
            stand.setLeftArmPose(rotation(pose,"leftArm",stand.getLeftArmPose()));
            stand.setRightArmPose(rotation(pose,"rightArm",stand.getRightArmPose()));
            stand.setLeftLegPose(rotation(pose,"leftLeg",stand.getLeftLegPose()));
            stand.setRightLegPose(rotation(pose,"rightLeg",stand.getRightLegPose()));
        }
        if(row.has("equipment")) for(var slot:row.getAsJsonObject("equipment").entrySet()) {
            require(SLOTS.contains(slot.getKey()),"Unsupported armor slot");
            stand.setItemSlot(EquipmentSlot.byName(slot.getKey()),item(slot.getValue().getAsString()));
        }
        require(l.noBlockCollision(stand,stand.getBoundingBox()) && !l.getBlockState(p.below()).isAir(),
                "Armor stand needs a floor and clear space at "+p);
        return stand;
    }

    private static Entity create(ServerLevel l,JsonObject row) {
        BlockPos p=pos(row.get("pos"));
        String kind=string(row,"kind");
        if(kind.equals("armor_stand")) return stand(l,p,row);
        Direction d=Direction.byName(get(row,"facing","south"));
        require(d!=null,"Unknown decoration direction");
        checked(p.relative(d.getOpposite()));
        HangingEntity entity;
        if(kind.equals("painting")) {
            require(d.getAxis()!=Direction.Axis.Y,"Paintings need vertical walls");
            var registry=l.registryAccess().lookupOrThrow(Registries.PAINTING_VARIANT);
            var variant=registry.get(Identifier.parse(get(row,"variant","kebab")))
                .orElseThrow(()->new IllegalArgumentException("Unknown painting variant"));
            entity=new Painting(l,p,d,variant);
            var box=entity.getBoundingBox();
            require(box.minX>=-48 && box.maxX<=48 && box.minY>=16 && box.maxY<=80 && box.minZ>=-48 && box.maxZ<=48,
                "Painting exceeds lab");
        } else {
            require(kind.equals("glow_item_frame") || kind.equals("item_frame"),"Unknown decoration");
            ItemFrame frame=kind.equals("glow_item_frame")?new GlowItemFrame(l,p,d):new ItemFrame(l,p,d);
            int rot=row.has("rotation")?integer(row.get("rotation")):0;
            require(rot>=0 && rot<8,"Frame rotation must be 0..7");
            if(row.has("item")) frame.setItem(item(string(row,"item")),false);
            frame.setRotation(rot);
            entity=frame;
        }
        require(entity.survives(),"No valid hanging space for "+kind+" at "+p);
        return entity;
    }

    static JsonArray add(ServerLevel l,JsonArray rows, Box bounds) {
        require(rows.size()<=256 && managed(l,bounds).size()+rows.size()<=256,"Decoration limit reached");
        var added=new ArrayList<Entity>();
        var result=new JsonArray();
        try {
            for(JsonElement e:rows) {
                var row=e.getAsJsonObject();
                require(bounds.bounds().isInside(pos(row.get("pos"))),"Anchor outside selection");
                Entity entity=create(l,row);
                if(entity instanceof ArmorStand)
                    require(l.getEntities(entity,entity.getBoundingBox(),other->other instanceof ArmorStand && other.isAlive()).isEmpty(),
                            "An armor stand already occupies this spot");
                entity.addTag(TAG);
                require(l.addFreshEntity(entity),"Could not spawn decoration");
                added.add(entity);
                result.add(describe(entity));
            }
        } catch(RuntimeException ex) {
            added.forEach(Entity::discard);
            throw ex;
        }
        return result;
    }

    static void replace(ServerLevel l,Box box,JsonArray rows) {
        if(list(l,box).equals(rows)) return;
        clear(l,box);
        add(l,rows,box);
    }

    static JsonArray transformed(ServerLevel level,Box source,BlockPos dest,WorldPlacement.Transform t) {
        JsonArray rows=list(level,source);
        for(JsonElement raw:rows) {
            JsonObject row=raw.getAsJsonObject();
            BlockPos local=pos(row.get("pos")).subtract(source.min());
            BlockPos p=t.point(local,source.dx(),source.dz(),dest);
            boolean flip=t.mirror()!=Mirror.NONE;
            if(row.has("facing")) {
                Direction d=t.facing(Direction.byName(string(row,"facing")));
                row.addProperty("facing",d.getName());
                if(row.has("rotation")) {
                    int r=integer(row.get("rotation"));
                    if(flip) r=-r;
                    if(d.getAxis()==Direction.Axis.Y) {
                        if(t.mirror()==Mirror.LEFT_RIGHT) r+=4;
                        r+=(d==Direction.UP?2:-2)*t.turns();
                    }
                    row.addProperty("rotation",Math.floorMod(r,8));
                } else if(flip) {
                    var painting=level.registryAccess().lookupOrThrow(Registries.PAINTING_VARIANT)
                        .get(Identifier.parse(string(row,"variant"))).orElseThrow();
                    if(painting.value().width()%2==0) p=p.relative(d.getClockWise());
                }
            } else {
                float yaw=angle(row.get("yaw"));
                if(t.mirror()==Mirror.FRONT_BACK) yaw=-yaw;
                if(t.mirror()==Mirror.LEFT_RIGHT) yaw=180-yaw;
                row.addProperty("yaw",(yaw+t.turns()*90)%360);
                if(flip) {
                    JsonObject pose=row.getAsJsonObject("pose"), mirrored=new JsonObject();
                    for(String part:PARTS) {
                        String key=part.startsWith("left")?part.replace("left","right"):part.replace("right","left");
                        JsonArray r=pose.getAsJsonArray(part);
                        mirrored.add(key,json("r",new float[]{angle(r.get(0)),-angle(r.get(1)),-angle(r.get(2))}).get("r"));
                    }
                    row.add("pose",mirrored);
                }
            }
            row.add("pos",json("p",xyz(checked(p))).get("p"));
        }
        return rows;
    }
}
