from functools import lru_cache
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
from sentence_transformers import SentenceTransformer
import torch.nn.functional as F
import numpy as np
import torch
import time

from huggingface_hub import login
from app.config import settings

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

@lru_cache(maxsize=1)
def ensure_hf_login():
    if settings.HUGGING_FACE_TOKEN:
        login(token=settings.HUGGING_FACE_TOKEN)


@lru_cache(maxsize=1)
def get_tokenizer():
    ensure_hf_login()
    return AutoTokenizer.from_pretrained("p208p2002/bart-squad-qg-hl", cache_dir="file/")


@lru_cache(maxsize=1)
def get_model_chat():
    ensure_hf_login()
    model = AutoModelForSeq2SeqLM.from_pretrained("p208p2002/bart-squad-qg-hl", cache_dir="file/")
    model.to(device)
    model.eval()
    return model

def chatbot(input_text_batch):
    start_time = time.time()
    tokenizer = get_tokenizer()
    model_chat = get_model_chat()
    
    # Tokenize using the recommended approach
    inputs = tokenizer(
        input_text_batch,
        return_tensors="pt",
        padding=True,
        truncation=True,
        max_length=100
    ).to(device)
    
    with torch.no_grad():
        output_ids = model_chat.generate(
            **inputs,  # Pass input_ids, attention_mask, etc.
            max_length=100,
            num_return_sequences=1,
            no_repeat_ngram_size=2,
            top_p=0.95,
            top_k=60,
            temperature=0.8,
            do_sample=True
        )
    
    generated_texts = [tokenizer.decode(output, skip_special_tokens=True) for output in output_ids]
    
    for text in generated_texts:
        print(text)
    
    print(f"Time taken for batch processing: {time.time() - start_time:.4f} seconds")
    
    return generated_texts


@lru_cache(maxsize=1)
def get_model_sim():
    ensure_hf_login()
    return SentenceTransformer('all-MiniLM-L6-v2', device=device, cache_folder="file/")


def similarity_score(target_sentence, other_sentences):
    if not other_sentences:
        return {}
    model_sim = get_model_sim()
    target_embedding = model_sim.encode([target_sentence], convert_to_tensor=True)
    other_embeddings = model_sim.encode(other_sentences, convert_to_tensor=True, batch_size=128)

    # Normalize embeddings
    target_embedding = F.normalize(target_embedding, p=2, dim=1)
    other_embeddings = F.normalize(other_embeddings, p=2, dim=1)

    # Compute cosine similarities
    similarities = torch.matmul(target_embedding, other_embeddings.T).squeeze(0)

    return {sentence: float(score) for sentence, score in zip(other_sentences, similarities)}



# from sklearn.cluster import DBSCAN
# from sklearn.metrics.pairwise import cosine_similarity
# import numpy as np

# # Step 1: Convert sentences to embeddings
# sentences = [
#     "Data science is an inter-disciplinary field.",
#     "Machine learning is a subfield of artificial intelligence.",
#     "Artificial intelligence is transforming various industries.",
#     "Data analysts use various techniques to analyze data.",
#     "Deep learning models are a subset of machine learning.",
#     "The economy is improving due to various reforms.",
#     "Environmental science is a crucial field for sustainable development.",
#     "Quantum computing will change the future of technology."
# ]

# # Initialize Sentence-BERT model
# model = SentenceTransformer('all-MiniLM-L6-v2')

# # Encode the sentences into embeddings
# embeddings = model.encode(sentences)

# # Step 2: Use DBSCAN to cluster sentences without specifying the number of clusters
# db = DBSCAN(eps=0.5, min_samples=2, metric='cosine')  # You can adjust eps and min_samples
# db.fit(embeddings)

# # Step 3: Identify the cluster of a given sentence
# target_sentence = "I want to learn about machine learning."

# # Convert the target sentence into its embedding
# target_embedding = model.encode([target_sentence])

# # Step 4: Find the cluster label of the target sentence
# target_label = db.labels_[np.argmin(cosine_similarity(target_embedding, embeddings))]

# # Step 5: Find sentences in the same cluster
# cluster_sentences = [sentences[i] for i in range(len(sentences)) if db.labels_[i] == target_label]

# # Print the result
# print(f"The group most similar to the sentence '{target_sentence}' is:")
# print(cluster_sentences)


#----

# outputs = model.generate(
#     **inputs, 
#     max_length=50, 
#     output_scores=True, 
#     return_dict_in_generate=True
# )

# # Get scores (list of tensors of shape [batch_size, vocab_size])
# scores = outputs.scores
# sequences = outputs.sequences

# batch_size = sequences.shape[0]
# seq_length = sequences.shape[1]

# log_probs = []
# for idx in range(batch_size):
#     total_log_prob = 0.0
#     for step in range(seq_length - 1):  # Skip prompt
#         token_id = sequences[idx, step + 1]  # Next token
#         logits = scores[step][idx]  # Logits for this step
#         log_prob = logits.log_softmax(dim=0)[token_id].item()
#         total_log_prob += log_prob
#     log_probs.append(total_log_prob)

# Lower total_log_prob = Higher complexity

# outputs = model.generate(
#     **inputs, 
#     max_length=50, 
#     num_beams=2, 
#     return_dict_in_generate=True
# )

# # Shape: [batch_size * num_return_sequences]
# beam_scores = outputs.sequences_scores  


# for text in texts:
#     # Track memory usage before the inference
#     memory_before = psutil.virtual_memory().used

#     # Measure time for the question
#     start_time = time.time()
#     result = model(text)
#     end_time = time.time()

#     # Track memory usage after the inference
#     memory_after = psutil.virtual_memory().used

#     # Calculate the time taken for this question
#     time_taken = end_time - start_time

#     # Calculate the memory used during this question's processing
#     memory_used = memory_after - memory_before

#     # Store the results
#     times_per_question.append(time_taken)
#     memory_usage_per_question.append(memory_used)
