from FlagEmbedding import BGEM3FlagModel

model = BGEM3FlagModel(
    "BAAI/bge-m3",
    use_fp16=False,
    device="cuda"
)

output = model.encode(
    ["Bệnh viện làm việc từ 7 giờ sáng đến 5 giờ chiều."],
    batch_size=1,
    max_length=512
)

print(output["dense_vecs"].shape)